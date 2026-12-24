"""Which system Chira runs on. Everything that calls Windows itself is in chira_win.py."""
import sys

WINDOWS = sys.platform == "win32"
