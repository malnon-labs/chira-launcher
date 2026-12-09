"""Engine detection from the exe itself: .NET by its PE header, classic GameMaker by its text."""
import struct
import tempfile
import unittest
from pathlib import Path

import _env  # noqa: F401  (test environment)
import chira_engines as engines


def pe(cli=False, extra=b""):
    """A minimal 32-bit PE file: MZ header, PE header, optional header with 16 data directories."""
    head = bytearray(0x40)
    head[0:2] = b"MZ"
    head[0x3C:0x40] = struct.pack("<I", 0x40)
    file_header = struct.pack("<HHIIIHH", 0x014C, 0, 0, 0, 0, 224, 0x0102)
    optional = bytearray(224)
    optional[0:2] = struct.pack("<H", 0x10B)
    if cli:
        optional[96 + 14 * 8:96 + 15 * 8] = struct.pack("<II", 0x2008, 0x48)
    return bytes(head) + b"PE\0\0" + file_header + bytes(optional) + extra


class Exes(unittest.TestCase):

    def write(self, data, name="Game.exe"):
        folder = Path(tempfile.mkdtemp())
        (folder / name).write_bytes(data)
        return folder / name

    def test_dotnet_by_its_header_not_by_the_text_mscoree(self):
        self.assertTrue(engines.is_dotnet(self.write(pe(cli=True))))
        native = self.write(pe(extra=b"\0mscoree.dll\0CorExitProcess\0"))   # Visual C++'s runtime names it
        self.assertFalse(engines.is_dotnet(native))
        self.assertNotEqual(engines.detect(native)["engine"], ".NET game")
        self.assertEqual(engines.detect(self.write(pe(cli=True)))["engine"], ".NET game")
        self.assertFalse(engines.is_dotnet(self.write(b"not an exe")))

    def test_classic_gamemaker(self):
        exe = self.write(pe(extra=b"\0This is a Game Maker game.\0"), "herocore gm5.exe")
        self.assertEqual(engines.detect(exe)["engine"], "GameMaker (classic)")


if __name__ == "__main__":
    unittest.main()
