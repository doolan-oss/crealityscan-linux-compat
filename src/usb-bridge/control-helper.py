#!/usr/bin/python3
"""Scoped UVC control transport; only explicitly supplied nodes verified as the
selected scanner model (PIKA_USB_PID, default the Pika's 0c0b).
Protocol: 64-byte token; <4I op,endpoint,selector,length>; request bytes;
reply <2I errno,length> + bytes. XU ops 1 GET_LEN, 2 GET_CUR, 3 SET_CUR, with
the extension unit in selector bits 8-15 (0, from helpers-v1 bridges, means 4).
Units and selectors are limited to PIKA_XU, or PIKA_XU_n for endpoint n (see
scanner-profile.h). One node per camera endpoint (PIKA_CAMERAS, default 2).
Standard ops 10 QUERYCTRL, 11 G_CTRL, 12 S_CTRL use real V4L2 IDs.
One operation per connection. No network except private loopback.
"""
import ctypes as C
import errno
import fcntl
import json
import os
from pathlib import Path
import signal
import socketserver
import struct
import sys
import threading
# The launcher's scanner models (scripts/ is mounted beside src/ in the sandbox).
sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'scripts'))
from models import camera_units, selectors

class Xu(C.Structure):
    _fields_ = [('unit', C.c_ubyte), ('selector', C.c_ubyte), ('query', C.c_ubyte),
                ('size', C.c_ushort), ('data', C.c_void_p)]
libc = C.CDLL(None, use_errno=True)
assert C.sizeof(Xu) == 16
XU_QUERY = 0xC0107521
G_CTRL, S_CTRL, QUERYCTRL = 0xC008561B, 0xC008561C, 0xC0445624
nodes = sys.argv[1:]
if len(nodes) != int(os.environ.get('PIKA_CAMERAS', '2')) or not 2 <= len(nodes) <= 4:
    raise SystemExit('usage: control-helper.py /dev/videoDEPTH /dev/videoRGB [more cameras, as PIKA_CAMERAS says]')
token = os.environ['PIKA_CAMERA_TOKEN'].encode()
if not 16 <= len(token) <= 63: raise SystemExit('invalid token')
expected_serial = os.environ['PIKA_USB_SERIAL']
expected_pid = os.environ.get('PIKA_USB_PID', '0c0b').lower()
def parse_units(text):
    """unit -> (GUID in descriptor byte order, allowed selector bitmask)"""
    return {} if text == 'none' else {int(u): (bytes.fromhex(g), int(m, 16)) for u, g, m in
                                      (item.split(':') for item in text.split(';'))}
units = parse_units(os.environ.get('PIKA_XU', '4:a15157a5c5f35e4a8d5a6854b8fa2716:7'))
endpoint_units = [parse_units(os.environ.get(f'PIKA_XU_{n}')) if os.environ.get(f'PIKA_XU_{n}') else units
                  for n in range(len(nodes))]

# The exposure mode the colour camera (the last one) gets for auto; see models.py.
colour_auto = int(os.environ.get('PIKA_COLOUR_AUTO_EXPOSURE', '0'))
if colour_auto not in (0,2,3): raise SystemExit('invalid PIKA_COLOUR_AUTO_EXPOSURE')
# That mode is only for when the scanner's white light is on: it does not adapt, so
# without the light the pictures come out almost black. The app switches the light
# with vendor property 156, usually after it has asked for auto exposure.
LIGHT_PROPERTY=156
colour={'auto':False,'light':False}   # guarded by the colour camera's lock
def light_request(payload):
    """True/False when a vendor command switches the white light, otherwise None"""
    if len(payload)<16 or payload[:2]!=b'GM' or struct.unpack_from('<H',payload,4)[0]!=2: return None
    key,value=struct.unpack_from('<Ii',payload,8)
    return bool(value) if key==LIGHT_PROPERTY else None

locks = [threading.RLock() for _ in nodes]
state = []
for index, node in enumerate(nodes):
    resolved = Path('/sys/class/video4linux', Path(node).name, 'device').resolve(strict=True)
    interface = resolved
    while not (interface / 'bInterfaceNumber').exists(): interface = interface.parent
    parent = interface.parent
    assert (parent/'idVendor').read_text().strip() == '2bc5'
    assert (parent/'idProduct').read_text().strip() == expected_pid
    assert (parent/'serial').read_text().strip() == expected_serial
    assert int((interface/'bInterfaceNumber').read_text().strip(),16) == index*2
    # Verify the measured XU descriptors, rather than relying only on the product ID.
    cameras = camera_units((parent/'descriptors').read_bytes())
    present = {(u, bytes.fromhex(g)) for _, found in cameras for u, g, m in found}
    assert all((unit, guid) in present for unit, (guid, mask) in endpoint_units[index].items())
    # Controls this camera's own descriptors list; uvcvideo refuses others (ENOENT).
    mine = next((found for number, found in cameras if number == index*2), [])
    declared = {}
    for u, g, m in mine: declared.setdefault(u, m)
    print(f'UNITS endpoint={index} interface={index*2}: ' +
          ('; '.join(f'unit {u} {g} selectors {selectors(m)}' for u, g, m in mine) or 'none') +
          f'; allowed {sorted(endpoint_units[index])}', flush=True)
    fd = os.open(node, os.O_RDWR | os.O_NONBLOCK | os.O_CLOEXEC | os.O_NOFOLLOW)
    state.append({'fd':fd,'saved':{},'declared':declared})

def xu(ep, unit, selector, query, length, payload=b''):
    fd, allowed = state[ep]['fd'], endpoint_units[ep]
    if unit not in allowed or not 1 <= selector <= 32 or not allowed[unit][1] >> (selector-1) & 1 or not 1 <= length <= 1024:
        raise OSError(errno.EINVAL,'XU bounds')
    data = C.create_string_buffer(length)
    if payload: C.memmove(data,payload,min(length,len(payload)))
    arg = Xu(unit,selector,query,length,C.addressof(data))
    if libc.ioctl(fd,XU_QUERY,C.byref(arg)) < 0:
        e=C.get_errno(); raise OSError(e,os.strerror(e))
    return data.raw

def ctrl_get(fd, key):
    data=bytearray(struct.pack('<Ii',key,0)); fcntl.ioctl(fd,G_CTRL,data,True)
    return struct.unpack('<Ii',data)[1]

def ctrl_set(fd,key,value):
    data=bytearray(struct.pack('<Ii',key,value)); fcntl.ioctl(fd,S_CTRL,data,True)

def set_colour_auto(fd):
    mode=colour_auto if colour['light'] else 0
    ctrl_set(fd,0x009a0901,mode)
    # Writing the mode makes the camera drop its gain: set it again.
    ctrl_set(fd,0x00980913,ctrl_get(fd,0x00980913))
    print(f'COLOUR auto exposure mode={mode} light={colour["light"]}',flush=True)

# Limit standard writes to standard camera properties actually requested by the bridge.
allowed_controls={0x00980900,0x00980901,0x00980902,0x00980903,0x0098090c,
                  0x00980910,0x00980913,0x0098091a,0x0098091b,0x0098091c,0x009a0901,0x009a0902}
class Handler(socketserver.BaseRequestHandler):
    def read(self,n):
        out=b''
        while len(out)<n:
            block=self.request.recv(n-len(out))
            if not block: raise EOFError
            out+=block
        return out
    def handle(self):
        self.request.settimeout(4)
        try:
            if self.read(64) != token.ljust(64,b'\0'): return
            op,ep,selector,n=struct.unpack('<4I',self.read(16))
            if ep>=len(nodes) or n>1024: return
            payload=self.read(n)
            out=b''; error=0; unit=None
            try:
                with locks[ep]:
                    fd=state[ep]['fd']
                    if op in (1,2,3):
                        unit=selector>>8 or 4; selector&=0xff
                        length=int.from_bytes(xu(ep,unit,selector,0x85,2),'little')
                        if not 0<length<=1024: raise OSError(errno.EOVERFLOW,'XU length')
                        if op==1: out=struct.pack('<I',length)
                        elif op==2: out=xu(ep,unit,selector,0x81,length)
                        else:
                            if n != length: raise OSError(errno.EINVAL,'XU length mismatch')
                            # Unmodified SDK commands only; no firmware/update API is invoked by our probe.
                            xu(ep,unit,selector,1,length,payload)
                            light=light_request(payload) if colour_auto else None
                            if light is not None:
                                # Endpoint 0's lock is held here; nothing takes the two in the other order.
                                with locks[-1]:
                                    changed=light!=colour['light']; colour['light']=light
                                    if changed and colour['auto']:
                                        # The light itself did switch, so do not report this as its failure.
                                        try: set_colour_auto(state[-1]['fd'])
                                        except OSError as e: print(f'COLOUR auto exposure failed: {e}',flush=True)
                    elif op==10:
                        b=bytearray(68); struct.pack_into('<I',b,0,selector)
                        fcntl.ioctl(fd,QUERYCTRL,b,True); out=bytes(b)
                    elif op==11: out=struct.pack('<i',ctrl_get(fd,selector))
                    elif op==12:
                        if selector not in allowed_controls or n!=4: raise OSError(errno.EINVAL,'control bounds')
                        saved=state[ep]['saved']; first=selector not in saved
                        if first: saved[selector]=ctrl_get(fd,selector)
                        value=struct.unpack('<i',payload)[0]
                        try:
                            if selector==0x009a0901 and colour_auto and ep==len(nodes)-1:
                                if value==0: set_colour_auto(fd)
                                else: ctrl_set(fd,selector,value)
                                colour['auto']=value==0
                            else: ctrl_set(fd,selector,value)
                        except OSError as e:
                            # Refused, such as white balance while it is automatic: nothing changed, and
                            # restoring it would be refused too, which made a normal session end as failed.
                            if first and e.errno==errno.EACCES: del saved[selector]
                            raise
                    else: raise OSError(errno.ENOTSUP,'operation')
            except OSError as e: error=e.errno
            declared=bool(state[ep]['declared'].get(unit,0)>>(selector-1)&1) if unit and selector else None
            print(json.dumps({'op':op,'endpoint':ep,'unit':unit,'selector':selector,'declared':declared,'request_length':n,
                              'request_header':payload[:24].hex() if op==3 else None,
                              'response_length':len(out),'errno':error,'error':errno.errorcode.get(error)}),flush=True)
            self.request.sendall(struct.pack('<2I',error,len(out))+out)
        except (OSError,EOFError): return
class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address=True
    daemon_threads=False
server=Server(('127.0.0.1',int(os.environ['PIKA_CONTROL_PORT'])),Handler)
# Wake serve_forever from a different thread; preserve cleanup on SIGTERM.
def stop(signum,frame): threading.Thread(target=server.shutdown,daemon=True).start()
signal.signal(signal.SIGTERM,stop)
signal.signal(signal.SIGINT,stop)
print(f'READY scoped UVC control helper for scanner 2bc5:{expected_pid}, extension units {sorted(units)}, '
      f'{len(nodes)} cameras',flush=True)
try: server.serve_forever(poll_interval=.1)
finally:
    server.server_close()
    restore_failed=False
    for ep,item in enumerate(state):
        # V4L2 rejects manual exposure writes while auto exposure is active.
        # Restore saved exposure under MANUAL, then restore saved auto mode last.
        if 0x009a0902 in item['saved'] and 0x009a0901 in item['saved']:
            try: ctrl_set(item['fd'],0x009a0901,1)
            except OSError as e:
                restore_failed=True
                print(f'RESTORE preparation failed endpoint={ep}: {e}',flush=True)
        for key,value in sorted(item['saved'].items(), key=lambda pair: pair[0]==0x009a0901):
            try: ctrl_set(item['fd'],key,value); print(f'RESTORED endpoint={ep} control={key:x} value={value}',flush=True)
            except OSError as e:
                restore_failed=True
                print(f'RESTORE FAILED endpoint={ep} control={key:x}: {e}',flush=True)
        os.close(item['fd'])
    print('CLOSED control helper',flush=True)
    if restore_failed:raise SystemExit(3)
