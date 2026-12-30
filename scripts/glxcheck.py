"""Ask the desktop for an OpenGL context, as Wine does when the app starts, and
print its renderer. Standard library only, so it can run under the system
interpreter with `python3 -I`. Exit status: 0 it works, 1 refused (also what Xlib
exits with on an X error, such as X_GLXCreateContext BadValue), 3 could not check."""
import ctypes as C
import sys

REFUSED, UNKNOWN = 1, 3


class VisualInfo(C.Structure):
    _fields_ = [('visual', C.c_void_p), ('visualid', C.c_ulong), ('screen', C.c_int), ('depth', C.c_int),
                ('cls', C.c_int), ('masks', C.c_ulong*3), ('colormap_size', C.c_int), ('bits_per_rgb', C.c_int)]


class WindowAttributes(C.Structure):
    _fields_ = [('background_pixmap', C.c_ulong), ('background_pixel', C.c_ulong), ('border_pixmap', C.c_ulong),
                ('border_pixel', C.c_ulong), ('bit_gravity', C.c_int), ('win_gravity', C.c_int),
                ('backing_store', C.c_int), ('backing_planes', C.c_ulong), ('backing_pixel', C.c_ulong),
                ('save_under', C.c_int), ('event_mask', C.c_long), ('do_not_propagate_mask', C.c_long),
                ('override_redirect', C.c_int), ('colormap', C.c_ulong), ('cursor', C.c_ulong)]


def check():
    try:
        x, gl = C.CDLL('libX11.so.6'), C.CDLL('libGL.so.1')
    except OSError:
        return UNKNOWN, 'libX11 or libGL not found'
    p, ulong = C.c_void_p, C.c_ulong
    for function, result, arguments in (
            (x.XOpenDisplay, p, [C.c_char_p]), (x.XDefaultScreen, C.c_int, [p]), (x.XRootWindow, ulong, [p, C.c_int]),
            (x.XCreateColormap, ulong, [p, ulong, p, C.c_int]), (x.XSync, C.c_int, [p, C.c_int]),
            (x.XCreateWindow, ulong, [p, ulong, C.c_int, C.c_int, C.c_uint, C.c_uint, C.c_uint, C.c_int, C.c_uint, p,
                                      ulong, C.POINTER(WindowAttributes)]),
            (gl.glXChooseVisual, C.POINTER(VisualInfo), [p, C.c_int, C.POINTER(C.c_int)]),
            (gl.glXCreateContext, p, [p, C.POINTER(VisualInfo), p, C.c_int]),
            (gl.glXMakeCurrent, C.c_int, [p, ulong, p]), (gl.glGetString, C.c_char_p, [C.c_uint])):
        function.restype, function.argtypes = result, arguments
    display = x.XOpenDisplay(None)
    if not display:
        return UNKNOWN, 'no X display'
    screen = x.XDefaultScreen(display)
    visual = gl.glXChooseVisual(display, screen, (C.c_int*6)(4, 5, 12, 24, 0))  # RGBA, DOUBLEBUFFER, DEPTH_SIZE 24
    if not visual:
        return REFUSED, 'no OpenGL visual'
    context = gl.glXCreateContext(display, visual, None, 1)
    x.XSync(display, 0)  # an X error ends the process here, with status 1
    if not context:
        return REFUSED, 'no OpenGL context'
    root = x.XRootWindow(display, screen)
    attributes = WindowAttributes(colormap=x.XCreateColormap(display, root, visual[0].visual, 0))
    window = x.XCreateWindow(display, root, 0, 0, 16, 16, 0, visual[0].depth, 1, visual[0].visual,
                             1 << 3 | 1 << 13, C.byref(attributes))  # CWBorderPixel, CWColormap; never shown
    made = gl.glXMakeCurrent(display, window, context)
    x.XSync(display, 0)
    renderer = gl.glGetString(0x1F01) if made else None
    return (0, renderer.decode(errors='replace')) if renderer else (REFUSED, 'the OpenGL context cannot be used')


if __name__ == '__main__':
    try:
        status, text = check()
    except Exception as error:  # status 1 is reserved for a refusal
        status, text = UNKNOWN, repr(error)
    print(text)
    sys.exit(status)
