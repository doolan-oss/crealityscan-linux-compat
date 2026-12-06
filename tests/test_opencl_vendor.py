"""Exercise the real Rusticl vendor interposer against a fake ICD loader."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]

# Platform name, platform vendor and GPU vendor ID come from the environment.
STUB = r'''
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
static int copy(const char *s, size_t size, void *value, size_t *ret) {
    size_t n = strlen(s) + 1;
    if (ret) *ret = n;
    if (value) { if (size < n) return -30; memcpy(value, s, n); }
    return 0;
}
int clGetPlatformInfo(void *p, unsigned param, size_t size, void *value, size_t *ret) {
    (void)p;
    if (param == 0x0902) return copy(getenv("FAKE_NAME"), size, value, ret);
    if (param == 0x0903) return copy(getenv("FAKE_VENDOR"), size, value, ret);
    return copy("OpenCL 3.0", size, value, ret);
}
int clGetDeviceIDs(void *p, uint64_t type, unsigned n, void **devices, unsigned *count) {
    (void)p; (void)type;
    if (n && devices) devices[0] = (void *)0x1;
    if (count) *count = 1;
    return 0;
}
int clGetDeviceInfo(void *d, unsigned param, size_t size, void *value, size_t *ret) {
    (void)d;
    if (param != 0x1001 || size < 4) return -30;
    *(uint32_t *)value = (uint32_t)strtoul(getenv("FAKE_DEVICE_VENDOR"), 0, 0);
    if (ret) *ret = 4;
    return 0;
}
'''

CHILD = r'''
import ctypes as C, sys
shim = C.CDLL(sys.argv[1])
fn = shim.clGetPlatformInfo
fn.argtypes = [C.c_void_p, C.c_uint, C.c_size_t, C.c_void_p, C.POINTER(C.c_size_t)]
size = C.c_size_t()
assert fn(C.c_void_p(1), 0x0903, 0, None, C.byref(size)) == 0
buf = C.create_string_buffer(size.value)
assert fn(C.c_void_p(1), 0x0903, size.value, buf, None) == 0
small = C.create_string_buffer(4)
too_small = fn(C.c_void_p(1), 0x0903, 4, small, None)
name = C.create_string_buffer(64)
assert fn(C.c_void_p(1), 0x0902, 64, name, None) == 0
print(buf.value.decode() + '|' + str(too_small) + '|' + name.value.decode())
'''


class OpenCLVendorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        d = Path(cls.tmp.name)
        (d / 'stub.c').write_text(STUB)
        subprocess.run(['gcc', '-shared', '-fPIC', d / 'stub.c', '-o', d / 'libOpenCL.so.1'], check=True)
        cls.shim = d / 'opencl-vendor.so'
        subprocess.run(['gcc', '-O2', '-Wall', '-Wextra', '-Werror', '-fPIC', '-shared',
                        ROOT / 'src/opencl/opencl-vendor.c', '-ldl', '-pthread', '-o', cls.shim], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_case(self, name='rusticl', vendor='Mesa/X.org', device='0x1002', enabled=True, guard=None):
        env = {k: v for k, v in os.environ.items() if not k.startswith(('CREALITY_', 'WINEPREFIX'))}
        env.update({'LD_LIBRARY_PATH': self.tmp.name, 'FAKE_NAME': name, 'FAKE_VENDOR': vendor,
                    'FAKE_DEVICE_VENDOR': device, 'WINEPREFIX': '/synthetic/prefix',
                    'CREALITY_PREFIX_GUARD': guard or '/synthetic/prefix'})
        if enabled: env['CREALITY_OPENCL_VENDOR_FIX'] = '1'
        out = subprocess.run([sys.executable, '-c', CHILD, str(self.shim)], env=env,
                             capture_output=True, text=True, check=True).stdout.strip()
        return out.split('|')

    def test_rusticl_amd_gpu_reports_amd_vendor(self):
        vendor, too_small, name = self.run_case()
        self.assertEqual(vendor, 'Advanced Micro Devices, Inc.')
        self.assertEqual(too_small, '-30')
        self.assertEqual(name, 'rusticl')  # other queries pass through

    def test_other_platforms_devices_and_guards_pass_through(self):
        self.assertEqual(self.run_case(name='Clover')[0], 'Mesa/X.org')
        self.assertEqual(self.run_case(device='0x8086')[0], 'Mesa/X.org')
        self.assertEqual(self.run_case(enabled=False)[0], 'Mesa/X.org')
        self.assertEqual(self.run_case(guard='/different/prefix')[0], 'Mesa/X.org')
        self.assertEqual(self.run_case(name='AMD Accelerated Parallel Processing',
                                       vendor='Advanced Micro Devices, Inc.')[0],
                         'Advanced Micro Devices, Inc.')


if __name__ == '__main__':
    unittest.main()
