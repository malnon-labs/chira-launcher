"""The tests' own protection: they must never run on the real library."""
import os
import subprocess
import sys
import tempfile
import unittest

from _env import ROOT


class Guard(unittest.TestCase):

    def test_a_launcher_module_loaded_first_is_refused(self):
        with tempfile.TemporaryDirectory() as home:
            env = {k: v for k, v in os.environ.items() if k not in ("CHIRA_TEST_HOME", "XDG_CONFIG_HOME")}
            env.update(HOME=home, USERPROFILE=home, APPDATA=home, LOCALAPPDATA=home)
            code = f"import sys; sys.path[:0] = [{str(ROOT / 'tests')!r}, {str(ROOT)!r}]; import chira_settings, _env"
            run = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True)
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("import _env before chira_", run.stderr)


if __name__ == "__main__":
    unittest.main()
