"""Arrow-key / controller navigation: the direction choice, the pad reader, device detection."""
import unittest

from _env import HOME, linux_only  # noqa: F401  (sets HOME first)
from PySide6.QtCore import QRect, Qt
from PySide6.QtWidgets import QApplication, QGridLayout, QLineEdit, QPushButton, QWidget

import chira_gamepad as pad
import chira_nav as nav

app = QApplication.instance() or QApplication([])


class Direction(unittest.TestCase):
    def setUp(self):
        #  [a] [b] [c]
        #  [d]     [e]
        #  [  wide   ]
        self.rects = {"a": QRect(0, 0, 100, 30), "b": QRect(120, 0, 100, 30), "c": QRect(240, 0, 100, 30),
                      "d": QRect(0, 50, 100, 30), "e": QRect(240, 50, 100, 30), "wide": QRect(0, 100, 340, 30)}

    def pick(self, start, dx, dy):
        others = [(k, r) for k, r in self.rects.items() if k != start]
        return nav.best_target(self.rects[start], others, dx, dy)

    def test_straight_ahead_wins(self):
        self.assertEqual(self.pick("a", 1, 0), "b")
        self.assertEqual(self.pick("b", 1, 0), "c")
        self.assertEqual(self.pick("a", 0, 1), "d")
        self.assertEqual(self.pick("c", 0, 1), "e")
        self.assertEqual(self.pick("d", 1, 0), "e")          # the gap in the middle is skipped
        self.assertEqual(self.pick("e", 0, -1), "c")

    def test_edges(self):
        self.assertIsNone(self.pick("c", 1, 0))
        self.assertIsNone(self.pick("a", 0, -1))
        self.assertEqual(self.pick("d", 0, 1), "wide")
        self.assertEqual(self.pick("wide", 0, -1), "d")      # the first one that lines up


class Keys(unittest.TestCase):
    def test_enter_presses_the_focused_button_and_arrows_leave_a_field_at_its_edge(self):
        page = QWidget()
        grid = QGridLayout(page)
        field, button = QLineEdit("ab"), QPushButton("Go")
        grid.addWidget(field, 0, 0)
        grid.addWidget(button, 0, 1)
        page.show()                      # no processEvents: earlier tests' windows have timers pending
        n = nav.Navigator.__new__(nav.Navigator)          # its methods only, no app-wide filter
        nav.Navigator.__init__(n, app)
        app.removeEventFilter(n)
        clicked = []
        button.clicked.connect(lambda: clicked.append(1))
        self.assertTrue(n.enter(button))
        button.animateClick = button.click                  # animateClick waits for the event loop
        n.enter(button)
        self.assertEqual(clicked, [1])
        self.assertTrue(nav.uses_arrow(field, 1, 0))
        self.assertFalse(nav.uses_arrow(field, 0, 1))      # up/down leave a one-line field
        self.assertFalse(nav.uses_arrow(button, 1, 0))
        page.close()


SAMPLE = """I: Bus=0003 Vendor=054c Product=09cc Version=8111
N: Name="Sony Interactive Entertainment Wireless Controller"
S: Sysfs=/devices/pci0000:00/0000:00:14.0/usb1/1-4/1-4:1.3/0003:054C:09CC.0004/input/input20
H: Handlers=event11 js0
B: KEY=7fdb000000000000 0 0 0 0

I: Bus=0003 Vendor=054c Product=09cc Version=8111
N: Name="Sony Interactive Entertainment Wireless Controller Motion Sensors"
S: Sysfs=/devices/pci0000:00/input/input21
H: Handlers=event12
B: ABS=3f

I: Bus=0003 Vendor=045e Product=028e Version=0001
N: Name="DSTX Virtual Xpad #1"
S: Sysfs=/devices/virtual/input/input35
H: Handlers=event30 js1
B: KEY=7cdb000000000000 0 0 0 0

I: Bus=0011 Vendor=0001 Product=0001 Version=ab83
N: Name="AT Translated Set 2 keyboard"
S: Sysfs=/devices/platform/i8042/serio0/input/input3
H: Handlers=sysrq kbd event3
B: KEY=402000000 3803078f800d001 feffffdfffefffff fffffffffffffffe
"""


class Pads(unittest.TestCase):
    def test_finds_real_pads_and_skips_their_virtual_mirrors(self):
        self.assertEqual(pad.gamepad_events(SAMPLE), [("/dev/input/event11", "054c")])
        only_virtual = SAMPLE.split("\n\n")[2]
        self.assertEqual(pad.gamepad_events(only_virtual), [("/dev/input/event30", "045e")])

    def test_buttons_hat_and_stick_become_presses(self):
        s = pad.PadState({pad.ABS_X: (0, 255), pad.ABS_Y: (0, 255)})
        self.assertEqual(s.feed(pad.EV_KEY, 0x130, 1, 0.0), ["a"])
        self.assertEqual(s.feed(pad.EV_KEY, 0x130, 0, 0.0), [])           # release: nothing
        self.assertEqual(s.feed(pad.EV_ABS, pad.ABS_HAT0Y, 1, 0.0), ["down"])
        self.assertEqual(s.tick(0.1), [])                                   # not yet repeating
        self.assertEqual(s.tick(pad.REPEAT_DELAY + 0.01), ["down"])        # held: repeats
        self.assertEqual(s.feed(pad.EV_ABS, pad.ABS_HAT0Y, 0, 1.0), [])
        self.assertEqual(s.feed(pad.EV_ABS, pad.ABS_X, 250, 1.0), ["right"])   # stick past 60 %
        self.assertEqual(s.feed(pad.EV_ABS, pad.ABS_X, 200, 1.0), [])          # still held (hysteresis)
        self.assertEqual(s.feed(pad.EV_ABS, pad.ABS_X, 128, 1.0), [])          # centred: released
        self.assertIsNone(s.held)

    def test_sony_face_buttons_by_position(self):
        xbox, sony = pad.PadState(), pad.PadState(vendor=pad.SONY)
        self.assertEqual(xbox.feed(pad.EV_KEY, 0x133, 1, 0), ["x"])
        self.assertEqual(sony.feed(pad.EV_KEY, 0x133, 1, 0), ["y"])         # △ is the top button
        self.assertEqual(sony.feed(pad.EV_KEY, 0x134, 1, 0), ["x"])         # □ the left one


class GamepadThread(unittest.TestCase):

    @linux_only
    def test_one_error_does_not_switch_the_gamepad_off(self):
        import threading
        from unittest import mock
        import chira_gamepad as gp
        scanned_again, calls = threading.Event(), []

        def scan():
            calls.append(1)
            if len(calls) == 1:
                raise RuntimeError("one odd device")
            scanned_again.set()
            return []
        with mock.patch.object(gp, "gamepad_events", scan), mock.patch.object(gp, "RETRY_AFTER", 0.01), \
                mock.patch.object(gp, "note_error", lambda *a, **k: None):
            pads = gp.Gamepads()
            try:
                self.assertTrue(scanned_again.wait(5))
            finally:
                pads.close()
                pads.thread.join(5)
        self.assertFalse(pads.thread.is_alive())


if __name__ == "__main__":
    unittest.main()
