/* Opt-in fix for AMD GPUs served by Mesa's Rusticl OpenCL driver (for example
 * integrated Radeon graphics without ROCm). The scan SDK's GPU finder (DGG,
 * including its subProcess1-4.exe helpers) only accepts platforms whose
 * CL_PLATFORM_VENDOR is a known GPU vendor string. Rusticl reports
 * "Mesa/X.org", so the SDK finds no GPU and scan preview fails with
 * OB_SCAN_ERROR_GRAPHICS_PROBLEM. Only the vendor string of a platform named
 * "rusticl" that has an AMD (0x1002) GPU device is changed; every other query,
 * platform and device passes through unchanged.
 *
 * Declares the few OpenCL types it needs, so no OpenCL headers are required. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <pthread.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

typedef int32_t cl_int;
typedef uint32_t cl_uint;
typedef uint64_t cl_device_type;
typedef struct _cl_platform_id *cl_platform_id;
typedef struct _cl_device_id *cl_device_id;
#define CL_SUCCESS 0
#define CL_INVALID_VALUE (-30)
#define CL_INVALID_PLATFORM (-32)
#define CL_PLATFORM_NAME 0x0902
#define CL_PLATFORM_VENDOR 0x0903
#define CL_DEVICE_TYPE_GPU (1 << 2)
#define CL_DEVICE_VENDOR_ID 0x1001

typedef cl_int (*platform_info_fn)(cl_platform_id, cl_uint, size_t, void *, size_t *);
typedef cl_int (*device_ids_fn)(cl_platform_id, cl_device_type, cl_uint, cl_device_id *, cl_uint *);
typedef cl_int (*device_info_fn)(cl_device_id, cl_uint, size_t, void *, size_t *);

static pthread_once_t once = PTHREAD_ONCE_INIT;
static platform_info_fn platform_info;
static device_ids_fn device_ids;
static device_info_fn device_info;
static int enabled;
static const char amd_vendor[] = "Advanced Micro Devices, Inc.";

static void initialize(void) {
    void *lib = dlopen("libOpenCL.so.1", RTLD_NOW | RTLD_LOCAL);
    if (lib) {
        platform_info = (platform_info_fn)dlsym(lib, "clGetPlatformInfo");
        device_ids = (device_ids_fn)dlsym(lib, "clGetDeviceIDs");
        device_info = (device_info_fn)dlsym(lib, "clGetDeviceInfo");
    }
    const char *opt = getenv("CREALITY_OPENCL_VENDOR_FIX");
    const char *prefix = getenv("WINEPREFIX");
    const char *guard = getenv("CREALITY_PREFIX_GUARD");
    enabled = opt && !strcmp(opt, "1") && prefix && guard && !strcmp(prefix, guard);
}

static int rusticl_amd(cl_platform_id platform) {
    char name[64] = {0};
    cl_device_id device;
    cl_uint count = 0, vendor = 0;
    return device_ids && device_info &&
        !platform_info(platform, CL_PLATFORM_NAME, sizeof(name) - 1, name, NULL) &&
        !strcmp(name, "rusticl") &&
        !device_ids(platform, CL_DEVICE_TYPE_GPU, 1, &device, &count) && count &&
        !device_info(device, CL_DEVICE_VENDOR_ID, sizeof(vendor), &vendor, NULL) &&
        vendor == 0x1002;
}

cl_int clGetPlatformInfo(cl_platform_id platform, cl_uint param, size_t size,
                         void *value, size_t *returned) {
    pthread_once(&once, initialize);
    if (!platform_info) return CL_INVALID_PLATFORM;
    if (!enabled || param != CL_PLATFORM_VENDOR || !rusticl_amd(platform))
        return platform_info(platform, param, size, value, returned);
    if (value && size < sizeof(amd_vendor)) return CL_INVALID_VALUE;
    if (value) memcpy(value, amd_vendor, sizeof(amd_vendor));
    if (returned) *returned = sizeof(amd_vendor);
    return CL_SUCCESS;
}
