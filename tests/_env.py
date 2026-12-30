"""Import this first in every test module: a throwaway HOME before any chira_* module computes its paths."""
import atexit
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

_early = sorted(m for m in sys.modules if m.startswith("chira_"))
if _early:          # they already hold the paths of the real home: the tests would delete the user's own library
    raise RuntimeError(f"import _env before {', '.join(_early)}")
if "CHIRA_TEST_HOME" not in os.environ:
    os.environ["CHIRA_TEST_HOME"] = tempfile.mkdtemp(prefix="chira-test-home-")
    atexit.register(shutil.rmtree, os.environ["CHIRA_TEST_HOME"], ignore_errors=True)
HOME = Path(os.environ["CHIRA_TEST_HOME"])
os.environ["HOME"] = str(HOME)
os.environ.pop("XDG_CONFIG_HOME", None)
if sys.platform == "win32":
    os.environ.update(USERPROFILE=str(HOME), APPDATA=str(HOME / "AppData" / "Roaming"),
                      LOCALAPPDATA=str(HOME / "AppData" / "Local"))
    # offscreen Qt looks for fonts only here
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "Fonts"))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def fake_dll(path, version="1.2.3.4", extra=b""):
    """A file with a VS_VERSION_INFO-like FileVersion string, enough for pe_file_version()."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = (b"MZ" + b"\0" * 64 + "FileVersion".encode("utf-16-le") + b"\0\0" + b"\0\0"
            + version.encode("utf-16-le") + b"\0\0" + extra)
    path.write_bytes(data)
    return path


import chira_gemma  # noqa: E402
real_gemma = {"gpu": chira_gemma.gpu, "installed": chira_gemma.installed}        # for test_gemma
chira_gemma.OFFERED = True                                                # its tests run on every system
chira_gemma.gpu, chira_gemma.installed = lambda: None, lambda: False      # never this PC's own card or download

import chira_covers  # noqa: E402  (after HOME: it computes paths)
_real_get = chira_covers._get


def _no_network(url, *args, **kwargs):
    """Local test servers (127.0.0.1) only: opening a game page looks up its description online."""
    from urllib.parse import urlsplit
    if urlsplit(url).hostname in ("127.0.0.1", "localhost"):
        return _real_get(url, *args, **kwargs)
    raise OSError(f"no network in tests: {url[:60]}")


chira_covers._get = _no_network

# Proton, Wine prefixes, AppImages, flatpaks and Unix permissions: things the Windows version does not have.
# test_windows.py holds what it does instead.
linux_only = unittest.skipIf(sys.platform == "win32", "Linux only")
