# -*- coding: utf-8 -*-
"""Small bilingual helper: Chinese on Chinese systems, English elsewhere."""
import os

_lang = "en"


def set_language(lang):
    global _lang
    code = str(lang or "en").strip().lower().replace("_", "-")
    _lang = "zh" if code.startswith("zh") else "en"
    return _lang


def get_language():
    return _lang


def tr(zh, en):
    return zh if _lang == "zh" else en


def detect_language():
    env = os.environ.get("MELORA_LANG", "").strip().lower()
    if env:
        return set_language(env)
    name = ""
    try:
        from PyQt6.QtCore import QLocale
        name = str(QLocale.system().name() or "").lower()
    except Exception:
        name = ""
    if not name:
        name = (os.environ.get("LANG") or os.environ.get("LANGUAGE") or "")
    return set_language("zh" if name.lower().startswith("zh") else "en")
