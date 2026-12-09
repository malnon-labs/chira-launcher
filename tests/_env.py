"""Import this first in every test module: a throwaway HOME before any chira_* module computes its paths."""
import os
import sys
import tempfile
from pathlib import Path

if "CHIRA_TEST_HOME" not in os.environ:
    os.environ["CHIRA_TEST_HOME"] = tempfile.mkdtemp(prefix="chira-test-home-")
HOME = Path(os.environ["CHIRA_TEST_HOME"])
os.environ["HOME"] = str(HOME)
os.environ.pop("XDG_CONFIG_HOME", None)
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


import chira_covers  # noqa: E402  (after HOME: it computes paths)
_real_get = chira_covers._get


def _no_network(url, *args, **kwargs):
    """Local test servers (127.0.0.1) only: opening a game page looks up its description online."""
    from urllib.parse import urlsplit
    if urlsplit(url).hostname in ("127.0.0.1", "localhost"):
        return _real_get(url, *args, **kwargs)
    raise OSError(f"no network in tests: {url[:60]}")


chira_covers._get = _no_network
