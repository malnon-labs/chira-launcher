"""Game controllers, without an extra library. On Windows through XInput (Xbox pads, and others through Steam
Input or DS4Windows); on Linux straight from /dev/input (evdev), without root. The rest is about Linux:

Any pad the kernel calls a gamepad (it has the "south" face button: A on Xbox pads, ✕ on PlayStation ones)
is used; the kernel gives every pad the same button names, so Xbox, PlayStation, 8BitDo and Switch pads all
work alike. The desktop already lets the logged-in user read them (the uaccess rule for joysticks).

A background thread turns the pad's events into named presses: up, down, left, right (D-pad or left stick,
repeated while held), a, b, x, y, lb, rb, start, select. Gamepads.pressed carries them to the GUI thread.
"""
import ctypes
import os
import re
import select
import struct
import threading
import time
try:
    import fcntl
except ImportError:          # Windows
    fcntl = None
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from chira_log import note_error
from chira_platform import WINDOWS

EVENT = struct.Struct("llHHi")                 # struct input_event on 64-bit Linux: time, type, code, value
EV_KEY, EV_ABS = 0x01, 0x03
BTN_SOUTH = 0x130
BUTTONS = {0x130: "a", 0x131: "b", 0x133: "x", 0x134: "y",            # south, east, north, west
           0x136: "lb", 0x137: "rb", 0x13a: "select", 0x13b: "start",
           0x220: "up", 0x221: "down", 0x222: "left", 0x223: "right"}  # BTN_DPAD_* (pads without a hat)
# 0x133 / 0x134 are the left and top face buttons on Xbox-style pads (xpad: X, Y); Sony's driver
# (hid-playstation) gives them the other way round (0x133 △ top, 0x134 □ left): swapped for Sony pads.
SONY = "054c"
ABS_X, ABS_Y, ABS_HAT0X, ABS_HAT0Y = 0x00, 0x01, 0x10, 0x11
DIRECTIONS = ("up", "down", "left", "right")
REPEAT_DELAY, REPEAT_EVERY = 0.40, 0.11        # seconds: a held direction moves again, like a held key
STICK_ON, STICK_OFF = 0.6, 0.35                # of the stick's half range: press past 60 %, let go under 35 %
DEVICES = Path("/proc/bus/input/devices")


def gamepad_events(text=None):
    """[(/dev/input/eventN, vendor id)] of every gamepad (a device with the south button), from
    /proc/bus/input/devices. Virtual pads (made by software: Steam Input, DS4-to-Xbox translators, input
    tools that hold a stick) are left out while a real pad is connected: they mirror it, so every press
    would count twice, or move things by themselves."""
    try:
        text = DEVICES.read_text(encoding="utf-8", errors="replace") if text is None else text
    except OSError:
        return []
    real, virtual = [], []
    for block in text.split("\n\n"):
        handlers = re.search(r"^H: Handlers=(.*)$", block, re.M)
        keys = re.search(r"^B: KEY=([0-9a-f ]+)$", block, re.M)
        if not handlers or not keys:
            continue
        words = keys.group(1).split()[::-1]                         # the kernel prints the highest word first
        word, bit = divmod(BTN_SOUTH, 64)
        if len(words) > word and int(words[word], 16) >> bit & 1:
            vendor = re.search(r"Vendor=([0-9a-f]{4})", block)
            is_virtual = re.search(r"^S: Sysfs=/devices/virtual/", block, re.M)
            (virtual if is_virtual else real).extend(
                ("/dev/input/" + h, vendor.group(1) if vendor else "")
                for h in handlers.group(1).split() if h.startswith("event"))
    return real or virtual


def _absinfo(fd, axis):
    """(minimum, maximum) of an axis (EVIOCGABS), or None."""
    request = (2 << 30) | (24 << 16) | (ord("E") << 8) | (0x40 + axis)
    try:
        _value, low, high, *_ = struct.unpack("6i", fcntl.ioctl(fd, request, bytes(24)))
        return (low, high) if high > low else None
    except OSError:
        return None


class PadState:
    """One pad: raw events in, named presses out (directions repeat while held)."""

    def __init__(self, ranges=None, vendor=""):
        self.ranges = ranges or {}                 # axis -> (min, max)
        self.names = dict(BUTTONS)
        if vendor == SONY:
            self.names[0x133], self.names[0x134] = "y", "x"
        self.stick = {"x": 0, "y": 0}              # -1 / 0 / 1 per stick axis, with hysteresis
        self.hat = {"x": 0, "y": 0}
        self.buttons = set()                       # D-pad buttons held
        self.held = None                           # the direction held now
        self.next_repeat = 0.0

    def _axis(self, value, axis):
        low, high = self.ranges.get(axis, (-32768, 32767))
        middle, half = (low + high) / 2, (high - low) / 2 or 1
        return (value - middle) / half

    def direction(self):
        x = self.hat["x"] or self.stick["x"] or (("right" in self.buttons) - ("left" in self.buttons))
        y = self.hat["y"] or self.stick["y"] or (("down" in self.buttons) - ("up" in self.buttons))
        if y:
            return "down" if y > 0 else "up"
        if x:
            return "right" if x > 0 else "left"
        return None

    def feed(self, kind, code, value, now):
        """One input_event -> the presses it makes."""
        out = []
        if kind == EV_KEY and code in self.names:
            name = self.names[code]
            if name in DIRECTIONS:
                (self.buttons.add if value else self.buttons.discard)(name)
            elif value == 1:                       # 1 press, 2 the kernel's auto-repeat, 0 release
                out.append(name)
        elif kind == EV_ABS and code in (ABS_HAT0X, ABS_HAT0Y):
            self.hat["x" if code == ABS_HAT0X else "y"] = (value > 0) - (value < 0)
        elif kind == EV_ABS and code in (ABS_X, ABS_Y):
            key = "x" if code == ABS_X else "y"
            v = self._axis(value, code)
            if abs(v) >= STICK_ON:
                self.stick[key] = 1 if v > 0 else -1
            elif abs(v) <= STICK_OFF:
                self.stick[key] = 0
        else:
            return out
        held = self.direction()
        if held != self.held:
            self.held = held
            if held:
                out.append(held)
                self.next_repeat = now + REPEAT_DELAY
        return out

    def tick(self, now):
        if self.held and now >= self.next_repeat:
            self.next_repeat = now + REPEAT_EVERY
            return [self.held]
        return []


# XInput's button bits -> the evdev code PadState knows
XINPUT = {0x1000: 0x130, 0x2000: 0x131, 0x4000: 0x133, 0x8000: 0x134, 0x0100: 0x136, 0x0200: 0x137,
          0x0020: 0x13a, 0x0010: 0x13b, 0x0001: 0x220, 0x0002: 0x221, 0x0004: 0x222, 0x0008: 0x223}


class XInputState(ctypes.Structure):
    _fields_ = [("packet", ctypes.c_uint32), ("buttons", ctypes.c_uint16), ("triggers", ctypes.c_uint8 * 2),
                ("lx", ctypes.c_int16), ("ly", ctypes.c_int16), ("rx", ctypes.c_int16), ("ry", ctypes.c_int16)]


def xinput_presses(state, before, now_buttons, lx, ly, now):
    """One XInput reading -> the presses it makes (state: PadState; before: the last reading's buttons)."""
    out = []
    for bit, code in XINPUT.items():
        if (before ^ now_buttons) & bit:
            out += state.feed(EV_KEY, code, 1 if now_buttons & bit else 0, now)
    out += state.feed(EV_ABS, ABS_X, lx, now)
    out += state.feed(EV_ABS, ABS_Y, -ly, now)           # up is positive there
    return out


RETRY_AFTER = 5.0     # seconds before reading the pads again after an unexpected error


class Gamepads(QObject):
    """Reads every connected pad in a daemon thread; pads plugged in later are found within 2 s."""
    pressed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.run, name="gamepads", daemon=True)
        self.thread.start()

    def close(self):
        self.stop.set()

    def run(self):
        while not self.stop.is_set():
            try:
                self.read_xinput() if WINDOWS else self.read_pads()
            except Exception as error:              # never take the app down for a controller
                note_error(error)
                self.stop.wait(RETRY_AFTER)         # then start over: one odd event must not end the session

    def read_xinput(self):
        read = ctypes.WinDLL("xinput1_4").XInputGetState
        pads, last_scan = {}, 0.0                   # slot -> (PadState, the buttons held)
        while not self.stop.is_set():
            now = time.monotonic()
            slots = list(pads)
            if now - last_scan > 2:                 # asking an empty slot is slow, so only now and then
                last_scan, slots = now, range(4)
            for slot in slots:
                reading = XInputState()
                if read(slot, ctypes.byref(reading)):
                    pads.pop(slot, None)            # not there, or unplugged
                    continue
                state, before = pads.get(slot) or (PadState(), 0)
                presses = xinput_presses(state, before, reading.buttons, reading.lx, reading.ly, now)
                pads[slot] = (state, reading.buttons)
                for name in presses + state.tick(now):
                    self.pressed.emit(name)
            self.stop.wait(0.016 if pads else 1.0)

    def read_pads(self):
        pads = {}                                   # fd -> (path, PadState)
        last_scan = 0.0
        try:
            while not self.stop.is_set():
                now = time.monotonic()
                if now - last_scan > 2:
                    last_scan = now
                    known = {path for path, _ in pads.values()}
                    for path, vendor in gamepad_events():
                        if path in known:
                            continue
                        try:
                            fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
                        except OSError:             # no permission, or unplugged meanwhile
                            continue
                        ranges = {a: r for a in (ABS_X, ABS_Y) if (r := _absinfo(fd, a))}
                        pads[fd] = (path, PadState(ranges, vendor))
                holding = any(state.held for _, state in pads.values())
                if not pads:
                    self.stop.wait(1.0)
                    continue
                ready, _, _ = select.select(list(pads), [], [], 0.03 if holding else 0.5)
                now = time.monotonic()
                for fd in ready:
                    try:
                        data = os.read(fd, EVENT.size * 64)
                    except OSError:                 # unplugged
                        os.close(fd)
                        pads.pop(fd, None)
                        continue
                    state = pads[fd][1]
                    for i in range(0, len(data) - EVENT.size + 1, EVENT.size):
                        _s, _us, kind, code, value = EVENT.unpack_from(data, i)
                        for name in state.feed(kind, code, value, now):
                            self.pressed.emit(name)
                for _, state in list(pads.values()):
                    for name in state.tick(now):
                        self.pressed.emit(name)
        finally:
            for fd in pads:
                try:
                    os.close(fd)
                except OSError:
                    pass
