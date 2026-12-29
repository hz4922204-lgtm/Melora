"""Window discovery for the local fallbacks (hidden KuGou / QQ windows)."""
import sys
import types
import unittest
from unittest import mock

import player_local


def make_win32gui(windows):
    """Build a tiny win32gui stand-in.

    ``windows`` is a list of dicts with hwnd, pid, title, cls, visible,
    iconic, rect and normal.
    """
    by_hwnd = {w["hwnd"]: w for w in windows}

    def enum_windows(callback, extra):
        for w in windows:
            callback(w["hwnd"], extra)

    def get_window_text(hwnd):
        return by_hwnd[hwnd].get("title", "")

    def get_class_name(hwnd):
        return by_hwnd[hwnd].get("cls", "")

    def is_window_visible(hwnd):
        return bool(by_hwnd[hwnd].get("visible"))

    def is_iconic(hwnd):
        return bool(by_hwnd[hwnd].get("iconic"))

    def get_window_rect(hwnd):
        return by_hwnd[hwnd].get("rect", (0, 0, 0, 0))

    def get_window_placement(hwnd):
        normal = by_hwnd[hwnd].get("normal", by_hwnd[hwnd].get("rect"))
        return (0, 2, (0, 0), (0, 0), normal)

    return types.SimpleNamespace(
        EnumWindows=enum_windows,
        GetWindowThreadProcessId=lambda hwnd: (0, by_hwnd[hwnd]["pid"]),
        GetWindowText=get_window_text,
        GetClassName=get_class_name,
        IsWindowVisible=is_window_visible,
        IsIconic=is_iconic,
        GetWindowRect=get_window_rect,
        GetWindowPlacement=get_window_placement,
    )


class WindowDiscoveryTests(unittest.TestCase):
    def find(self, fn, name, windows, exe):
        win32gui = make_win32gui(windows)
        win32process = types.SimpleNamespace(
            GetWindowThreadProcessId=lambda hwnd: (0, {w["hwnd"]: w for w in windows}[hwnd]["pid"]))
        table = [(w["pid"], 0, exe) for w in windows]
        with mock.patch.object(player_local, "_toolhelp_process_table",
                               return_value=table), \
                mock.patch.dict(sys.modules, {"win32gui": win32gui,
                                              "win32process": win32process}):
            return fn()

    def test_kugou_hidden_to_tray_is_still_discovered(self):
        hwnd = 0x1001
        windows = [{
            "hwnd": hwnd, "pid": 111, "title": "Song - 酷狗音乐",
            "cls": "kugou_ui", "visible": False, "iconic": True,
        }]
        self.assertEqual(
            self.find(player_local._find_kugou_window, "kugou",
                      windows, "kugou.exe"), hwnd)

    def test_kugou_prefers_a_visible_restored_window(self):
        hidden = 0x1001
        visible = 0x1002
        windows = [
            {"hwnd": hidden, "pid": 111, "title": "Song - 酷狗音乐",
             "cls": "kugou_ui", "visible": False, "iconic": True},
            {"hwnd": visible, "pid": 111, "title": "Song - 酷狗音乐",
             "cls": "kugou_ui", "visible": True, "iconic": False},
        ]
        self.assertEqual(
            self.find(player_local._find_kugou_window, "kugou",
                      windows, "kugou.exe"), visible)

    def test_kugou_desktop_lyrics_window_is_ignored(self):
        lyric = 0x1003
        main = 0x1004
        windows = [
            {"hwnd": lyric, "pid": 111, "title": "桌面歌词 - 酷狗音乐",
             "cls": "kugou_ui", "visible": True, "iconic": False},
            {"hwnd": main, "pid": 111, "title": "Song - 酷狗音乐",
             "cls": "kugou_ui", "visible": True, "iconic": False},
        ]
        self.assertEqual(
            self.find(player_local._find_kugou_window, "kugou",
                      windows, "kugou.exe"), main)

    def test_qq_minimised_window_uses_its_normal_rect(self):
        hwnd = 0x2001
        windows = [{
            "hwnd": hwnd, "pid": 222, "title": "晴天 - 周杰伦",
            "cls": "TXGuiFoundation", "visible": True, "iconic": True,
            "rect": (-32000, -32000, -31840, -31972),
            "normal": (347, 125, 1573, 925),
        }]
        self.assertEqual(
            self.find(player_local._find_qq_window, "qq",
                      windows, "qqmusic.exe"), hwnd)

    def test_qq_hidden_window_is_accepted(self):
        hwnd = 0x2002
        windows = [{
            "hwnd": hwnd, "pid": 222, "title": "晴天 - 周杰伦",
            "cls": "TXGuiFoundation", "visible": False, "iconic": True,
            "rect": (-32000, -32000, -31840, -31972),
            "normal": (347, 125, 1573, 925),
        }]
        self.assertEqual(
            self.find(player_local._find_qq_window, "qq",
                      windows, "qqmusic.exe"), hwnd)

    def test_qq_tiny_auxiliary_window_is_rejected(self):
        hwnd = 0x2003
        windows = [{
            "hwnd": hwnd, "pid": 222, "title": "晴天 - 周杰伦",
            "cls": "TXGuiFoundation", "visible": True, "iconic": False,
            "rect": (0, 0, 200, 100), "normal": (0, 0, 200, 100),
        }]
        self.assertEqual(
            self.find(player_local._find_qq_window, "qq",
                      windows, "qqmusic.exe"), 0)


if __name__ == "__main__":
    unittest.main()
