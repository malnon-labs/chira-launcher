"""Which running programs have a window on the desktop? Used to notice a game whose window is gone while its process
stays (chira_launch.track_play).

Linux asks the X server (games run through Wine use X11, also on a Wayland desktop) with libxcb, which reports errors
instead of ending the program like Xlib. Windows that are minimised or on another desktop count. A game drawn
straight on Wayland, in VR or in another X server is not seen: callers may only trust "gone" for a game whose window
they saw before. No Qt here.
"""
import ctypes
import ctypes.util

import chira_win as win
from chira_platform import WINDOWS

CARDINAL, WINDOW = 6, 33                     # predefined X atoms


class _Cookie(ctypes.Structure):
    _fields_ = [("sequence", ctypes.c_uint)]


class _Screens(ctypes.Structure):
    _fields_ = [("data", ctypes.POINTER(ctypes.c_uint32)), ("rem", ctypes.c_int), ("index", ctypes.c_int)]


_LIB = []


def _library():
    """(libxcb, libc) with their signatures set, or None where there is none."""
    if not _LIB:
        try:
            x = ctypes.CDLL(ctypes.util.find_library("xcb") or "libxcb.so.1")
            c = ctypes.CDLL(None)
        except (OSError, TypeError):
            _LIB.append(None)
            return None
        p, u32, u8 = ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint8
        for name, result, args in (
                ("xcb_connect", p, [ctypes.c_char_p, p]), ("xcb_connection_has_error", ctypes.c_int, [p]),
                ("xcb_disconnect", None, [p]), ("xcb_get_setup", p, [p]),
                ("xcb_setup_roots_iterator", _Screens, [p]),
                ("xcb_intern_atom", _Cookie, [p, u8, ctypes.c_uint16, ctypes.c_char_p]),
                ("xcb_intern_atom_reply", ctypes.POINTER(u32), [p, _Cookie, p]),
                ("xcb_get_property", _Cookie, [p, u8, u32, u32, u32, u32, u32]),
                ("xcb_get_property_reply", p, [p, _Cookie, p]),
                ("xcb_get_property_value", ctypes.POINTER(u32), [p]),
                ("xcb_get_property_value_length", ctypes.c_int, [p])):
            function = getattr(x, name)
            function.restype, function.argtypes = result, args
        c.free.restype, c.free.argtypes = None, [p]
        _LIB.append((x, c))
    return _LIB[0]


def _x11_pids():
    lib = _library()
    if lib is None:
        return None
    x, c = lib
    connection = x.xcb_connect(None, None)
    try:
        if x.xcb_connection_has_error(connection):
            return None

        def atom(name):
            reply = x.xcb_intern_atom_reply(connection, x.xcb_intern_atom(connection, 0, len(name), name), None)
            value = reply[2] if reply else 0         # the reply's 8-byte header, then the atom
            c.free(ctypes.cast(reply, ctypes.c_void_p))
            return value

        def ask(window, prop, kind):
            return x.xcb_get_property(connection, 0, window, prop, kind, 0, 65536)

        def numbers(cookie):
            reply = x.xcb_get_property_reply(connection, cookie, None)
            if not reply:                            # the window closed just now
                return None
            values = x.xcb_get_property_value(reply)[:x.xcb_get_property_value_length(reply) // 4]
            c.free(reply)
            return values
        clients, pid = atom(b"_NET_CLIENT_LIST"), atom(b"_NET_WM_PID")
        screens = x.xcb_setup_roots_iterator(x.xcb_get_setup(connection))
        windows = numbers(ask(screens.data[0], clients, WINDOW)) if screens.rem else None
        if windows is None:
            return None
        cookies = [ask(window, pid, CARDINAL) for window in windows]
        return {n for cookie in cookies for n in numbers(cookie) or ()}
    finally:
        x.xcb_disconnect(connection)


def window_pids():
    """The pids of the programs that have a window, or None when that can't be told here."""
    try:
        return win.window_pids() if WINDOWS else _x11_pids()
    except (OSError, AttributeError, ValueError):
        return None
