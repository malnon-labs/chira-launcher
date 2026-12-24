"""The window can be made small again. In its own process: it needs a real event loop, and in the shared one
that would also run the timers of windows other tests have left behind."""
import os
import subprocess
import sys
import unittest
from pathlib import Path

SCRIPT = """
import test_launcher_gui as gui
from PySide6.QtWidgets import QApplication
gui.write_profiles()
w = gui.fresh()
w.show()
w.tabs.setCurrentWidget(w.game_page)
for height in (560, 1000, 560):
    w.resize(912, height)
    for _ in range(10):
        QApplication.processEvents()
    print("HEIGHT", w.height(), w.hero.height(), flush=True)
print("HFW", w.hasHeightForWidth(), gui.v2.WINDOWS, flush=True)
import os
os._exit(0)
"""


class WindowHeight(unittest.TestCase):
    def test_the_window_can_be_made_small_again(self):
        """The banner takes a share of the page's height; that height must not become the window's minimum."""
        result = subprocess.run([sys.executable, "-c", SCRIPT], cwd=Path(__file__).parent, capture_output=True,
                                text=True, timeout=120, env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})
        lines = [line.split() for line in result.stdout.splitlines()]
        heights = [(int(x[1]), int(x[2])) for x in lines if x and x[0] == "HEIGHT"]
        self.assertEqual(len(heights), 3, result.stderr[-2000:])
        self.assertEqual(heights[2], heights[0])
        self.assertGreater(heights[1][1], heights[0][1])               # and the banner still grows with the window
        hfw = next(x[1:] for x in lines if x and x[0] == "HFW")
        self.assertNotEqual(hfw, ["True", "True"])                     # what Qt needs on Windows; not seen offscreen


if __name__ == "__main__":
    unittest.main()
