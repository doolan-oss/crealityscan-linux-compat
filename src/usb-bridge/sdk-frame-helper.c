/* Streams the explicitly selected camera endpoints (two, or PIKA_CAMERAS) of
 * the scanner model named in PIKA_USB_PID (the Pika by default). Never scans
 * /dev or resets USB; verifies VID/PID via sysfs before opening. Only the
 * stream modes listed in PIKA_MODES_n (scanner-profile.h) are accepted.
 */
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <linux/videodev2.h>
#include <poll.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <unistd.h>
#include <libyuv/convert.h>
#include <libyuv/convert_argb.h>
#include <libyuv/convert_from_argb.h>
#include <sys/wait.h>
#include <time.h>
#include <netinet/tcp.h>
#include <sys/file.h>
#include "scanner-profile.h"
#include "scanner-node.h"
/* A device header the kernel passed on, with the kernel time of its frame.
 * state: 0 none, 1 seen once, 2 confirmed by a second header. Kept per camera in
 * memory shared by the stream processes, so it outlives a stream restart. */
struct device_clock { int state; uint64_t us; uint32_t pts; unsigned char header[12]; };
static struct device_clock *clocks;
struct metadata_capture { int fd,streaming; void *maps[4]; size_t lengths[4]; unsigned count; uint32_t pending_sequence; unsigned pending_length; unsigned char pending[256];
  struct device_clock suspect; unsigned rebuilt; };
struct capture {
  struct metadata_capture meta;
  int fd, streaming;
  void *maps[4];
  size_t lengths[4];
  unsigned count;
  uint32_t sequence;
  unsigned frame_bytes, width, height;
  int compressed, variable;
  struct v4l2_format previous_format;
  struct v4l2_streamparm previous_rate;
  int have_format, have_rate;
};
static volatile sig_atomic_t stopping;
static int cleanup_failed;
static void stop_handler(int sig) { (void)sig; stopping = 1; }
static int xioctl(int fd, unsigned long req, void *arg) {
  int r;
  do {
    r = ioctl(fd, req, arg);
  } while (r < 0 && errno == EINTR);
  if (r < 0)
    fprintf(stderr, "V4L2 ioctl 0x%lx failed: errno=%d %s\n", req, errno, strerror(errno));
  return r;
}
static int all(int fd, void *data, size_t n, int sending) {
  char *p = data;
  while (n && !stopping) {
    ssize_t r = sending ? send(fd, p, n, MSG_NOSIGNAL) : recv(fd, p, n, 0);
    if (r < 0 && errno == EINTR)
      continue;
    if (r <= 0)
      return -1;
    p += r;
    n -= r;
  }
  return n ? -1 : 0;
}
static int metadata_open(struct metadata_capture *m,const char *node) {
  if(!node||!scanner_node(node))return -1;
  m->fd=open(node,O_RDWR|O_NONBLOCK|O_CLOEXEC|O_NOFOLLOW);if(m->fd<0)return -1;
  struct v4l2_format fmt={.type=V4L2_BUF_TYPE_META_CAPTURE};
  if(xioctl(m->fd,VIDIOC_G_FMT,&fmt)||fmt.fmt.meta.dataformat!=V4L2_META_FMT_UVC)return -1;
  struct v4l2_requestbuffers req={.count=4,.type=V4L2_BUF_TYPE_META_CAPTURE,.memory=V4L2_MEMORY_MMAP};
  if(xioctl(m->fd,VIDIOC_REQBUFS,&req)||!req.count||req.count>4)return -1;
  m->count=req.count;
  for(unsigned i=0;i<req.count;i++){
    struct v4l2_buffer b={.type=req.type,.memory=req.memory,.index=i};
    if(xioctl(m->fd,VIDIOC_QUERYBUF,&b))return -1;
    m->lengths[i]=b.length;m->maps[i]=mmap(NULL,b.length,PROT_READ|PROT_WRITE,MAP_SHARED,m->fd,b.m.offset);
    if(m->maps[i]==MAP_FAILED||xioctl(m->fd,VIDIOC_QBUF,&b))return -1;
  }
  enum v4l2_buf_type type=V4L2_BUF_TYPE_META_CAPTURE;
  if(xioctl(m->fd,VIDIOC_STREAMON,&type))return -1;
  m->streaming=1;fprintf(stderr,"METADATA STREAMON %s\n",node);return 0;
}
static void metadata_close(struct metadata_capture *m){
  if(m->fd<0)return;
  enum v4l2_buf_type type=V4L2_BUF_TYPE_META_CAPTURE;
  if(m->streaming&&xioctl(m->fd,VIDIOC_STREAMOFF,&type))cleanup_failed=1;
  for(unsigned i=0;i<m->count;i++)if(m->maps[i]&&m->maps[i]!=MAP_FAILED)munmap(m->maps[i],m->lengths[i]);
  struct v4l2_requestbuffers req={.type=type,.memory=V4L2_MEMORY_MMAP};
  if(xioctl(m->fd,VIDIOC_REQBUFS,&req))cleanup_failed=1;
  close(m->fd);m->fd=-1;
}
static unsigned metadata_frame(struct metadata_capture *m,uint32_t sequence,unsigned char *uvc){
  if(m->pending_length){
    if(m->pending_sequence==sequence){unsigned n=m->pending_length;memcpy(uvc,m->pending,n);m->pending_length=0;return n;}
    if(m->pending_sequence>sequence)return 0;
    m->pending_length=0;
  }
  for(unsigned attempt=0;attempt<8&&!stopping;attempt++){
    struct pollfd p={.fd=m->fd,.events=POLLIN};
    if(poll(&p,1,200)<=0)return 0;
    struct v4l2_buffer b={.type=V4L2_BUF_TYPE_META_CAPTURE,.memory=V4L2_MEMORY_MMAP};
    if(xioctl(m->fd,VIDIOC_DQBUF,&b))return 0;
    unsigned length=0;
    if(b.index<m->count&&b.bytesused<=m->lengths[b.index]&&b.sequence>=sequence){
      const unsigned char *data=m->maps[b.index];
      for(unsigned pos=0;pos+12<=b.bytesused;){
        unsigned n=data[pos+10];if(n<2||pos+10+n>b.bytesused)break;
        if(n>=12&&(data[pos+11]&0x0c)==0x0c){memcpy(uvc,data+pos+10,n);length=n;if(n>12)break;}
        pos+=10+n;
      }
      if(sequence<5)fprintf(stderr,"UVC metadata sequence=%u bytes=%u header=%u flags=%02x\n",sequence,b.bytesused,length,length?uvc[1]:0);
    }
    uint32_t meta_sequence=b.sequence;
    if(xioctl(m->fd,VIDIOC_QBUF,&b))return 0;
    if(meta_sequence==sequence)return length;
    if(meta_sequence>sequence){m->pending_sequence=meta_sequence;m->pending_length=length;memcpy(m->pending,uvc,length);return 0;}
  }
  return 0;
}
/* uvcvideo drops a 12-byte header whose SCR repeats the previous one, and the
 * Otter Lite Basic changes its SCR only every 2 s or so, so most frames arrive
 * with an empty metadata buffer. Rebuild such a header: the SCR is the repeated
 * one, and the PTS continues from the last good PTS by the time elapsed between
 * the two frames' kernel timestamps. The scanner's PTS clock is 1 MHz (its
 * dwClockFrequency); measured drift against the kernel clock was about 15 us/s.
 * The first PTS of a stream can be stale (30 ms up to minutes), so a PTS that
 * disagrees with a confirmed clock is replaced until a second one backs it up. */
static uint32_t clock_pts(const struct device_clock *k,uint64_t us){return k->pts+(uint32_t)(us-k->us);}
static int clock_agrees(const struct device_clock *k,uint64_t us,uint32_t pts){
  int32_t off=(int32_t)(pts-clock_pts(k,us));
  uint64_t age=us>k->us?us-k->us:0,limit=5000+age/10000;
  return (uint64_t)(off<0?-(int64_t)off:off)<=limit;
}
static unsigned metadata_rebuild(struct metadata_capture *m,unsigned endpoint,unsigned length,uint64_t us,unsigned char *uvc){
  if(length>12||!clocks)return length;
  struct device_clock *own=&clocks[endpoint];
  if(length==12){
    struct device_clock k={.state=1,.us=us,.pts=uvc[2]|uvc[3]<<8|uvc[4]<<16|(uint32_t)uvc[5]<<24};
    memcpy(k.header,uvc,12);
    if((own->state&&clock_agrees(own,us,k.pts))||(m->suspect.state&&clock_agrees(&m->suspect,us,k.pts)))k.state=2;
    if(k.state==2||own->state<2){*own=k;m->suspect.state=0;return 12;}
    m->suspect=k;memcpy(own->header+6,uvc+6,6);
  }
  const struct device_clock *k=own;
  /* No header from this camera yet: all cameras share the scanner's clock. */
  for(unsigned i=0;!k->state&&i<PROFILE_MAX_CAMERAS;i++)if(clocks[i].state)k=&clocks[i];
  if(!k->state)return 0;
  uint32_t pts=clock_pts(k,us);
  memcpy(uvc,k->header,12);
  uvc[2]=pts;uvc[3]=pts>>8;uvc[4]=pts>>16;uvc[5]=pts>>24;
  if(!m->rebuilt++)fprintf(stderr,"endpoint %u: rebuilding UVC headers the kernel left out\n",endpoint);
  return 12;
}
static void capture_close(struct capture *c) {
  if (c->fd < 0)
    return;
  if (c->streaming) {
    enum v4l2_buf_type type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
    if (xioctl(c->fd, VIDIOC_STREAMOFF, &type)) cleanup_failed = 1;
  }
  metadata_close(&c->meta);
  for (unsigned i = 0; i < c->count; i++)
    if (c->maps[i] && c->maps[i] != MAP_FAILED)
      munmap(c->maps[i], c->lengths[i]);
  struct v4l2_requestbuffers req = {0};
  req.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
  req.memory = V4L2_MEMORY_MMAP;
  if (xioctl(c->fd, VIDIOC_REQBUFS, &req)) cleanup_failed = 1;
  if (c->have_format && xioctl(c->fd, VIDIOC_S_FMT, &c->previous_format)) cleanup_failed = 1;
  if (c->have_rate && xioctl(c->fd, VIDIOC_S_PARM, &c->previous_rate)) cleanup_failed = 1;
  fprintf(stderr, "CLOSED: stream stopped, buffers released, prior format/rate restored (any ioctl error fails cleanup)\n");
  close(c->fd);
  c->fd = -1;
}
static int capture_open(struct capture *c, const char *node, const char *metanode, uint32_t fourcc, unsigned fps,
                        unsigned width, unsigned height) {
  memset(c, 0, sizeof(*c));
  c->fd = -1;c->meta.fd=-1;
  if (!scanner_node(node)) {
    fprintf(stderr, "Refused node not belonging to scanner 2bc5:%04x\n", scanner_pid());
    return -1;
  }
  c->fd = open(node, O_RDWR | O_NONBLOCK | O_CLOEXEC | O_NOFOLLOW);
  if (c->fd < 0) { perror("open video device"); return -1; }
  fprintf(stderr, "OPEN %s verified scanner 2bc5:%04x\n", node, scanner_pid());
  struct v4l2_capability cap = {0};
  if (xioctl(c->fd, VIDIOC_QUERYCAP, &cap) < 0)
    return -1;
  uint32_t caps = cap.capabilities & V4L2_CAP_DEVICE_CAPS ? cap.device_caps
                                                          : cap.capabilities;
  if (!(caps & V4L2_CAP_VIDEO_CAPTURE) || !(caps & V4L2_CAP_STREAMING))
    return -1;
  c->previous_format.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
  c->previous_rate.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
  c->have_format = !xioctl(c->fd, VIDIOC_G_FMT, &c->previous_format);
  c->have_rate = !xioctl(c->fd, VIDIOC_G_PARM, &c->previous_rate);
  if (!c->have_format || !c->have_rate) return -1;
  struct v4l2_format fmt = {0};
  fmt.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
  fmt.fmt.pix.width = width;
  fmt.fmt.pix.height = height;
  fmt.fmt.pix.pixelformat = fourcc;
  fmt.fmt.pix.field = V4L2_FIELD_NONE;
  if (xioctl(c->fd, VIDIOC_S_FMT, &fmt) < 0) return -1;
  fprintf(stderr, "NEGOTIATED: %ux%u fourcc=%.4s stride=%u size=%u\n",
          fmt.fmt.pix.width, fmt.fmt.pix.height, (char *)&fmt.fmt.pix.pixelformat,
          fmt.fmt.pix.bytesperline, fmt.fmt.pix.sizeimage);
  c->compressed = fourcc == V4L2_PIX_FMT_MJPEG;
  c->width = width; c->height = height;
  c->frame_bytes = width * height * (fourcc == V4L2_PIX_FMT_YUYV ? 2 : 1);
  /* Y10 frames are passed on as the camera sends them: 16-bit or packed 10-bit
   * samples, up to 2 bytes per pixel, whatever uvcvideo reports. */
  c->variable = c->compressed || fourcc == V4L2_PIX_FMT_Y10;
  if (fourcc == V4L2_PIX_FMT_Y10) c->frame_bytes = width * height * 2;
  if (fmt.fmt.pix.width != width || fmt.fmt.pix.height != height ||
      fmt.fmt.pix.pixelformat != fourcc || fmt.fmt.pix.sizeimage > width * height * 3 ||
      (fourcc == V4L2_PIX_FMT_Y10 && (fmt.fmt.pix.bytesperline > width * 2 || fmt.fmt.pix.sizeimage > c->frame_bytes)) ||
      (!c->variable && fmt.fmt.pix.bytesperline != width * (fourcc == V4L2_PIX_FMT_YUYV ? 2 : 1))) {
    fprintf(stderr, "Unsupported negotiated format; requested %ux%u %.4s\n", width, height, (char *)&fourcc); return -1;
  }
  struct v4l2_streamparm sp = {0};
  sp.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
  sp.parm.capture.timeperframe.numerator = 1;
  sp.parm.capture.timeperframe.denominator = fps;
  if (xioctl(c->fd, VIDIOC_S_PARM, &sp) < 0 ||
      sp.parm.capture.timeperframe.numerator != 1 ||
      sp.parm.capture.timeperframe.denominator != fps) {
    fprintf(stderr, "Frame rate %u refused; camera chose %u/%u\n", fps, sp.parm.capture.timeperframe.numerator,
            sp.parm.capture.timeperframe.denominator);
    return -1;
  }
  struct v4l2_requestbuffers req = {0};
  req.count = 4;
  req.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
  req.memory = V4L2_MEMORY_MMAP;
  if (xioctl(c->fd, VIDIOC_REQBUFS, &req) < 0 || !req.count || req.count > 4)
    return -1;
  c->count = req.count;
  for (unsigned i = 0; i < c->count; i++) {
    struct v4l2_buffer b = {0};
    b.type = req.type;
    b.memory = req.memory;
    b.index = i;
    if (xioctl(c->fd, VIDIOC_QUERYBUF, &b) < 0)
      return -1;
    c->lengths[i] = b.length;
    c->maps[i] = mmap(NULL, b.length, PROT_READ | PROT_WRITE, MAP_SHARED, c->fd,
                      b.m.offset);
    if (c->maps[i] == MAP_FAILED || xioctl(c->fd, VIDIOC_QBUF, &b) < 0)
      return -1;
  }
  if(metadata_open(&c->meta,metanode))return -1;
  enum v4l2_buf_type type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
  if (xioctl(c->fd, VIDIOC_STREAMON, &type) < 0)
    return -1;
  fprintf(stderr, "STREAMON: %s %ux%u %.4s %ufps raw physical buffers\n", node, width, height, (char *)&fourcc, fps);
  c->streaming = 1;
  return 0;
}
/* Decode an MJPEG frame to BGR24 (with an argb buffer) or NV12. Returns the
 * decoded size, or 0 if the frame is damaged. */
static uint32_t color_frame(const unsigned char *jpeg,size_t length,unsigned char *argb,unsigned char *out,int w,int h){
  int dw=0,dh=0,pixel_count=w*h;
  if(MJPGSize(jpeg,length,&dw,&dh)||dw!=w||dh!=h)return 0;
  if(argb)return MJPGToARGB(jpeg,length,argb,w*4,w,h,w,h)||ARGBToRGB24(argb,w*4,out,w*3,w,h)?0:pixel_count*3;
  return MJPGToNV12(jpeg,length,out,w,out+pixel_count,w,w,h,w,h)?0:pixel_count*3/2;
}
static int capture_frame(struct capture *c, unsigned char *out, uint32_t *header, unsigned char *meta) {
  struct pollfd p = {.fd = c->fd, .events = POLLIN};
  int r;
  do {
    r = poll(&p, 1, 2000);
  } while (r < 0 && errno == EINTR && !stopping);
  if (r <= 0 || !(p.revents & POLLIN)) {
    fprintf(stderr, "CAPTURE FAILED: poll=%d revents=0x%x after maximum 2000ms; errno=%d\n", r, p.revents, r < 0 ? errno : 0);
    return -1;
  }
  struct v4l2_buffer b = {0};
  b.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
  b.memory = V4L2_MEMORY_MMAP;
  if (xioctl(c->fd, VIDIOC_DQBUF, &b) < 0)
    return -1;
  if (b.sequence < 5 || !(b.sequence % 120)) fprintf(stderr, "DQBUF: sequence=%u bytes=%u flags=0x%x timestamp=%ld.%06ld\n",
          b.sequence, b.bytesused, b.flags, (long)b.timestamp.tv_sec, (long)b.timestamp.tv_usec);
  int ok = b.index < c->count && (c->compressed ? b.bytesused > 0 && b.bytesused <= c->width * c->height * 3 :
                                   c->variable ? b.bytesused > 0 && b.bytesused <= c->frame_bytes : b.bytesused == c->frame_bytes) &&
           b.bytesused <= c->lengths[b.index] &&
           !(b.flags & V4L2_BUF_FLAG_ERROR);
  if (ok) {
    memcpy(out, c->maps[b.index], b.bytesused);
    uint64_t us = (uint64_t)b.timestamp.tv_sec * 1000000 + b.timestamp.tv_usec;
    header[1] = b.bytesused; header[2] = b.sequence; header[3] = b.flags;
    header[4] = us; header[5] = us >> 32;
  }
  if (xioctl(c->fd, VIDIOC_QBUF, &b) < 0)
    return -1;
  if(!ok)return 1;
  header[6]=metadata_frame(&c->meta,header[2],meta);
  return 0;
}

/* Authenticated private protocol v2. Setup: token[64], magic 'PIK2', endpoint,
 * fourcc, fps, width, height as uint32 little endian; the mode must be listed
 * for that endpoint in PIKA_MODES_n. NV12/BGR3 are decoded from the camera's
 * MJPEG at the same size and rate. Reply errno uint32. 'N': header[8] then raw payload.
 * Header = errno, length, native sequence, flags, monotonic usec lo/hi, 0, 0.
 * 'S': stop, restore original format/rate, reply errno and close connection.
 * All camera endpoints can stream concurrently in separate child processes.
 * Without PIKA_METADATA_REQUIRED=0, a frame must come with its UVC metadata.
 */
static int load_modes(unsigned endpoint, profile_modes *modes) {
  char name[16]; snprintf(name, sizeof(name), "PIKA_MODES_%u", endpoint);
  const char *text = getenv(name);
  if (!text) text = profile_default_modes_for(endpoint);
  if (text && !profile_parse_modes(text, modes)) return 0;
  fprintf(stderr, "Invalid %s: %s\n", name, text ? text : "(not set)");
  return -1;
}
static unsigned camera_count(void) {
  const char *text = getenv("PIKA_CAMERAS");
  unsigned cameras;
  return text && !profile_parse_cameras(text, &cameras) ? cameras : profile_default_cameras;
}
static void client(int sock, const char **nodes) {
  char token[64], expected[64] = {0}; uint32_t req[6], status = 0;
  const char *secret = getenv("PIKA_CAMERA_TOKEN");
  if (!secret || strlen(secret) >= sizeof(expected)) return;
  strcpy(expected, secret);
  if (all(sock, token, 64, 0) || memcmp(token, expected, 64) || all(sock, req, sizeof(req), 0)) return;
  profile_modes modes;
  if (req[0] != 0x324b4950 || req[1] >= camera_count() || load_modes(req[1], &modes)) return;
  fprintf(stderr, "STREAM REQUEST endpoint=%u %.4s %ux%u %ufps\n", req[1], (char *)&req[2], req[4], req[5], req[3]);
  if (!profile_find(&modes, req[2], req[4], req[5], req[3])) {
    fprintf(stderr, "Refused: mode not offered for this scanner\n"); return;
  }
  const unsigned width = req[4], height = req[5];
  const size_t pixel_count = (size_t)width * height;
  char lockname[32]; snprintf(lockname, sizeof(lockname), "frame-endpoint-%u.lock", req[1]);
  int lockfd = open(lockname, O_CREAT | O_RDWR | O_CLOEXEC | O_NOFOLLOW, 0600);
  if (lockfd < 0 || flock(lockfd, LOCK_EX | LOCK_NB)) {
    status = EBUSY; all(sock, &status, 4, 1); if (lockfd >= 0) close(lockfd); return;
  }
  int convert_nv12=req[1]&&req[2]==V4L2_PIX_FMT_NV12;
  int convert_rgb=req[1]&&req[2]==V4L2_PIX_FMT_BGR24;
  int convert_color=convert_nv12||convert_rgb;
  struct capture c = {.fd = -1};
  char metadata_name[32]; snprintf(metadata_name, sizeof(metadata_name), "PIKA_METADATA_%u", req[1]);
  const char *optional = getenv("PIKA_METADATA_REQUIRED");
  int metadata_required = !optional || strcmp(optional, "0");
  if (capture_open(&c, nodes[req[1]], getenv(metadata_name), convert_color?V4L2_PIX_FMT_MJPEG:req[2], req[3],
                   width, height)) status = errno ? errno : EIO;
  if (!all(sock, &status, 4, 1) && !status) {
    unsigned char *pixels = malloc(pixel_count * 3);
    unsigned char *converted = convert_color?malloc(pixel_count*3):NULL;
    unsigned char *argb = convert_rgb?malloc(pixel_count*4):NULL;
    if(convert_rgb)fprintf(stderr,"COLOR CONVERSION: real MJPEG decoded to BGR24; original UVC metadata preserved\n");
    if(convert_nv12)fprintf(stderr,"COLOR CONVERSION: real MJPEG decoded to NV12; original UVC metadata preserved\n");
    char op;
    while (pixels && (!convert_color||converted)&&(!convert_rgb||argb) && !stopping && !all(sock, &op, 1, 0)) {
      if (op == 'S') {
        capture_close(&c); status = cleanup_failed ? EIO : 0;
        all(sock, &status, 4, 1); break;
      }
      if (op != 'N') break;
      uint32_t h[8] = {0};unsigned char meta[256]={0};
      /* A restarted stream often begins with a burst of frame fragments, dozens
       * within a few ms: skip damaged frames for up to 1.5 s before giving up.
       * The kernel does not flag every colour fragment; those fail to decode. */
      unsigned damaged=0;struct timespec start,now;clock_gettime(CLOCK_MONOTONIC,&start);
      for(unsigned skipped=0;skipped<8;){
        int r=capture_frame(&c,pixels,h,meta);
        if(!r&&convert_color&&!(h[1]=color_frame(pixels,h[1],argb,converted,(int)width,(int)height)))r=1;
        if(r>0){
          damaged++;clock_gettime(CLOCK_MONOTONIC,&now);
          if(!stopping&&(now.tv_sec-start.tv_sec)*1000+(now.tv_nsec-start.tv_nsec)/1000000<1500)continue;
        }
        if(r){h[0]=r<0&&errno?errno:EIO;break;}
        if(!metadata_required)h[6]=metadata_rebuild(&c.meta,req[1],h[6],(uint64_t)h[5]<<32|h[4],meta);
        if(h[6])break;
        skipped++;
      }
      if(damaged)fprintf(stderr,"endpoint %u: skipped %u damaged frames%s\n",req[1],damaged,h[0]?", giving up":"");
      if(!h[0]&&!h[6]){
        if(metadata_required){h[0]=ENODATA;fprintf(stderr,"No paired UVC metadata after 8 frames\n");}
        else if(!(h[2]%120)||h[2]<5)fprintf(stderr,"endpoint %u: frame %u sent without UVC metadata\n",req[1],h[2]);
      }
      unsigned char *output=convert_color?converted:pixels;
      if (all(sock, h, sizeof(h), 1) || h[0] || all(sock, output, h[1], 1) || all(sock,meta,h[6],1)) break;
    }
    free(argb);free(converted);free(pixels);
  }
  capture_close(&c); close(lockfd);
}
/* Lets the launcher confirm, before starting the app, that this helper build
 * understands the selected model's profile. */
static int check_profile(void) {
  const char *pid = getenv("PIKA_USB_PID");
  unsigned value;
  if (pid && profile_parse_pid(pid, &value)) { fprintf(stderr, "Invalid PIKA_USB_PID: %s\n", pid); return 2; }
  const char *cameras = getenv("PIKA_CAMERAS");
  unsigned count;
  if (cameras && profile_parse_cameras(cameras, &count)) { fprintf(stderr, "Invalid PIKA_CAMERAS: %s\n", cameras); return 2; }
  printf("PROFILE scanner 2bc5:%04x, %u cameras\n", scanner_pid(), camera_count());
  for (unsigned endpoint = 0; endpoint < camera_count(); endpoint++) {
    profile_modes modes;
    if (load_modes(endpoint, &modes)) return 2;
    for (unsigned i = 0; i < modes.count; i++) {
      const profile_mode *m = &modes.modes[i];
      printf("endpoint %u: %.4s %ux%u at", endpoint, (const char *)&m->fourcc, m->width, m->height);
      for (unsigned r = 0; r < m->count; r++) printf(" %u", m->rates[r]);
      printf(" fps\n");
    }
  }
  return 0;
}
int main(int argc, char **argv) {
  if (argc == 2 && !strcmp(argv[1], "--check-profile")) return check_profile();
  if (argc != (int)camera_count() + 1) return 2;
  for (int i = 1; i < argc; i++) if (!scanner_node(argv[i])) return 2;
  const char *port = getenv("PIKA_CAMERA_PORT"); char *end;
  long number = port ? strtol(port, &end, 10) : 0;
  if (!number || *end || number < 1024 || number > 65535) return 2;
  struct sigaction sa = {.sa_handler = stop_handler};
  sigaction(SIGTERM, &sa, NULL); sigaction(SIGINT, &sa, NULL); signal(SIGPIPE, SIG_IGN);
  int listener = socket(AF_INET, SOCK_STREAM | SOCK_CLOEXEC, 0), yes = 1;
  if (listener < 0) return 2;
  setsockopt(listener, SOL_SOCKET, SO_REUSEADDR, &yes, sizeof(yes));
  struct sockaddr_in a = {.sin_family = AF_INET, .sin_port = htons(number), .sin_addr.s_addr = htonl(INADDR_LOOPBACK)};
  if (bind(listener, (void *)&a, sizeof(a)) || listen(listener, 2)) return 2;
  pid_t children[8] = {0};
  clocks = mmap(NULL, PROFILE_MAX_CAMERAS * sizeof(*clocks), PROT_READ | PROT_WRITE, MAP_SHARED | MAP_ANONYMOUS, -1, 0);
  if (clocks == MAP_FAILED) return 2;
  printf("READY private raw frame service v2 for scanner 2bc5:%04x, %u cameras\n", scanner_pid(), camera_count()); fflush(stdout);
  while (!stopping) {
    for (unsigned i = 0; i < 8; i++) if (children[i]) {
      int status; if (waitpid(children[i], &status, WNOHANG) > 0) { if (status) cleanup_failed = 1; children[i] = 0; }
    }
    struct pollfd p = {.fd = listener, .events = POLLIN};
    if (poll(&p, 1, 100) <= 0) continue;
    int sock = accept4(listener, NULL, NULL, SOCK_CLOEXEC); if (sock < 0) continue;
    setsockopt(sock,IPPROTO_TCP,TCP_NODELAY,&yes,sizeof(yes));
    struct timeval timeout = {.tv_sec = 4};
    setsockopt(sock, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof(timeout));
    setsockopt(sock, SOL_SOCKET, SO_SNDTIMEO, &timeout, sizeof(timeout));
    unsigned i; for (i = 0; i < 8 && children[i]; i++);
    if (i == 8) { close(sock); continue; }
    pid_t pid = fork();
    if (!pid) { close(listener); cleanup_failed = 0; client(sock, (const char **)&argv[1]); close(sock); _exit(cleanup_failed ? 3 : 0); }
    if (pid > 0) children[i] = pid;
    close(sock);
  }
  close(listener);
  for (unsigned i = 0; i < 8; i++) if (children[i]) kill(children[i], SIGTERM);
  for (unsigned i = 0; i < 8; i++) if (children[i]) { int status; waitpid(children[i], &status, 0); if (status) cleanup_failed = 1; }
  return cleanup_failed ? 3 : 0;
}
