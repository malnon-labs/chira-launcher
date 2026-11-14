"""Small error log: exceptions the launcher deliberately survives (a site is down, a download fails) are still
written down, with where they happened, in the launcher's cache folder (errors.log, kept under 1 MB)."""
import threading
import time
import traceback
from pathlib import Path

from chira_settings import APP_ID, CACHE_DIR, DATA_DIR  # noqa: E402,F401

ERROR_LOG = CACHE_DIR / "errors.log"
_lock = threading.Lock()


def note_error(error, where=""):
    try:
        frames = traceback.extract_tb(error.__traceback__)
        at = f"{Path(frames[-1].filename).name}:{frames[-1].lineno} {frames[-1].name}" if frames else where
        line = (f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {at}{'  ' + where if where and frames else ''}  "
                f"{type(error).__name__}: {str(error)[:300]}\n")
        with _lock:
            ERROR_LOG.parent.mkdir(parents=True, exist_ok=True)
            if ERROR_LOG.is_file() and ERROR_LOG.stat().st_size > 1_000_000:
                ERROR_LOG.replace(ERROR_LOG.with_suffix(".old.log"))
            with open(ERROR_LOG, "a", encoding="utf-8") as handle:
                handle.write(line)
    except Exception:          # logging must never break the caller
        pass
