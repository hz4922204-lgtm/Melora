"""Run with python -m unittest discover -s tests (no player required)."""
import math
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import QApplication, QMainWindow

from gl_viz import _cover_layout
from main import VizWindow


class CoverTests(unittest.TestCase):
    def test_card_corners_stay_on_screen(self):
        for w, h in [(320, 200), (720, 1280), (1080, 1920), (900, 900),
                     (1024, 768), (1451, 1000), (1920, 1080), (3440, 1440)]:
            with self.subTest(size=(w, h)):
                for t in range(60):
                    x, y, r = _cover_layout(w, h, 1.0, t)
                    angle = 0.010 * math.sin(t * 0.22)
                    extent = r * (abs(math.cos(angle)) + abs(math.sin(angle)))
                    self.assertGreater(min(x, w - x, y, h - y), extent)

    def test_widescreen_layout_is_unchanged(self):
        for w, h in [(1280, 720), (1920, 1080), (2560, 1600)]:
            self.assertEqual(_cover_layout(w, h, 0.5, 0.0),
                             (0.840 * w, 0.410 * h, 0.235 * h * 1.004))


class _WindowHarness(VizWindow):
    """Use real Qt window flags without audio, networking or a system tray."""
    def __init__(self):
        QMainWindow.__init__(self)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint)
        self._is_fullscreen = self.click_through = False
        self._tray = self.bar = self.widget = self.hud = None
        self._bar_timer = QTimer(self)


class FullscreenTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_fullscreen_survives_lock_and_restores_geometry(self):
        window = _WindowHarness()
        self.addCleanup(window.hide)
        window.setGeometry(40, 50, 600, 360)
        window.show()
        self.app.processEvents()
        original = window.geometry()
        window.enter_fullscreen()
        self.assertTrue(window.isFullScreen())
        for locked in (True, False):
            window._toggle_lock(locked)
            self.app.processEvents()
            self.assertTrue(window.isFullScreen())
            transparent = Qt.WindowType.WindowTransparentForInput
            self.assertEqual(bool(window.windowFlags() & transparent), locked)
        window.exit_fullscreen()
        self.app.processEvents()
        self.assertFalse(window.isFullScreen())
        self.assertEqual(window.geometry(), original)


if __name__ == "__main__":
    unittest.main()
