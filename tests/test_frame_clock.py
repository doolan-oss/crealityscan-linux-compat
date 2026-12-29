"""The frame helper's rebuilt UVC timestamps, using the real C code and simulated cameras."""
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT/'src/usb-bridge/sdk-frame-helper.c'
HARNESS = r'''
#define main helper_main
#include "%s"
#undef main
static struct device_clock mem[PROFILE_MAX_CAMERAS];
static void header(unsigned char *u, uint32_t pts) {
  memset(u, 0, 256); u[0] = 12; u[1] = 0x0c;
  for (int i = 0; i < 4; i++) u[2+i] = pts >> 8*i;
}
static uint32_t pts_of(const unsigned char *u) { return u[2] | u[3]<<8 | u[4]<<16 | (uint32_t)u[5]<<24; }
/* 30 fps for 20 s; the device clock drifts 15 us/s and a header survives every `every` frames.
 * Prints: frames without a timestamp, steps backwards, worst error in us once settled. */
static void run(const char *name, uint32_t offset, int every, uint32_t stale) {
  struct metadata_capture m = {0}; unsigned char u[256]; uint32_t last = 0; int none = 0, back = 0, worst = 0;
  memset(mem, 0, sizeof mem); clocks = mem;
  for (int i = 0; i < 600; i++) {
    uint64_t us = 5000000000ull + (uint64_t)i * 1000000 / 30;
    uint32_t truth = (uint32_t)(us + us / 1000000 * 15) + offset; unsigned length = 0;
    if (i %% every == 0) { header(u, i ? truth : truth - stale); length = 12; }
    if (!metadata_rebuild(&m, 0, length, us, u)) { none++; continue; }
    int32_t error = (int32_t)(pts_of(u) - truth); if (error < 0) error = -error;
    if (i > 3 * every && error > worst) worst = error;
    if (i && (int32_t)(pts_of(u) - last) <= 0) back++;
    last = pts_of(u);
  }
  printf("%%s %%d %%d %%d\n", name, none, back, worst);
}
int main(void) {
  if (!freopen("/dev/null", "w", stderr)) return 1;
  run("steady", 12345, 60, 0);
  run("every-frame", 12345, 1, 0);
  run("wraparound", 0xffffffffu - (uint32_t)5010000000ull, 60, 0);
  run("stale-start", 12345, 60, 120000000);
  /* A second camera without a header of its own uses the scanner's shared clock. */
  struct metadata_capture a = {0}, b = {0}; unsigned char u[256];
  memset(mem, 0, sizeof mem); header(u, 1000); metadata_rebuild(&a, 0, 12, 1000000, u);
  memset(u, 0, sizeof u); unsigned n = metadata_rebuild(&b, 1, 0, 1033333, u);
  printf("shared %%u %%u\n", n, pts_of(u));
  memset(mem, 0, sizeof mem); printf("no-clock %%u\n", metadata_rebuild(&b, 1, 0, 1033333, u));
  return 0;
}
'''


@unittest.skipUnless(shutil.which('gcc') and Path('/usr/include/libyuv.h').exists(), 'needs gcc and libyuv headers')
class FrameClockTests(unittest.TestCase):
    def test_rebuilt_timestamps(self):
        with tempfile.TemporaryDirectory() as d:
            code = Path(d)/'clock.c'; code.write_text(HARNESS % SOURCE)
            subprocess.run(['gcc', '-O1', '-Wall', code, '-lyuv', '-o', Path(d)/'clock'], check=True)
            out = subprocess.run([Path(d)/'clock'], capture_output=True, text=True, check=True).stdout
        results = {name: list(map(int, re.findall(r'\d+', rest))) for name, rest in
                   (line.split(' ', 1) for line in out.splitlines())}
        for name in ('steady', 'every-frame', 'wraparound', 'stale-start'):
            with self.subTest(name):
                none, back, worst = results[name]
                self.assertEqual((none, back), (0, 0))
                self.assertLess(worst, 100)
        self.assertEqual(results['shared'], [12, 1000 + 33333])
        self.assertEqual(results['no-clock'], [0])


if __name__ == '__main__':
    unittest.main()
