"""Covers are decoded at the size they are shown, not at full size."""
import unittest
from unittest import mock

from _env import HOME
import chira_common as common
from PySide6.QtCore import QBuffer, QSize, Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

app = QApplication.instance() or QApplication([])


def jpeg(width, height):
    image, buffer = QImage(width, height, QImage.Format_RGB32), QBuffer()
    image.fill(0xff3366)
    buffer.open(QBuffer.WriteOnly)
    image.save(buffer, "JPG")
    return bytes(buffer.data())


class Decode(unittest.TestCase):

    def test_scaled_while_decoding_keeping_the_shape(self):
        data = jpeg(800, 400)
        self.assertEqual(common.load_image(data, QSize(100, 100)).size(), QSize(100, 50))
        self.assertEqual(common.load_image(data, QSize(100, 100), Qt.KeepAspectRatioByExpanding).size(),
                         QSize(200, 100))

    def test_a_small_cover_is_scaled_up_like_before(self):
        self.assertEqual(common.load_image(jpeg(20, 10), QSize(100, 100)).size(), QSize(100, 50))

    def test_from_a_file_and_the_content_decides_the_format(self):
        path = HOME / "cover.img"
        path.write_bytes(jpeg(300, 300))
        self.assertEqual(common.load_image(path, QSize(30, 60)).size(), QSize(30, 30))

    def test_a_format_that_does_not_say_its_size(self):           # ICNS
        class Silent(common.QImageReader):
            def size(self):
                return QSize()
        with mock.patch.object(common, "QImageReader", Silent):
            self.assertEqual(common.load_image(jpeg(800, 400), QSize(100, 100)).size(), QSize(100, 50))

    def test_not_an_image(self):
        self.assertTrue(common.load_image(b"<html>", QSize(10, 10)).isNull())
        self.assertTrue(common.load_image(HOME / "missing.img", QSize(10, 10)).isNull())


if __name__ == "__main__":
    unittest.main()
