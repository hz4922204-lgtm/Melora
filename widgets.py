'''On-screen control bar used by main.VizWindow.'''
from PyQt6 import QtCore, QtGui, QtWidgets

FONT = 'Segoe UI'
ACCENT = '#8b5cf6'
QSS = '''
QWidget#bar {
    background: rgba(14, 14, 22, 190);
    border: 1px solid #474761;
    border-radius: 12px;
}
QLabel { color: #b8b8c8; background: transparent; border: none; }
QLabel#title { color: #eeeeff; font-size: 13px; font-weight: 600; }
QLabel#status { color: #8a8a9a; font-size: 10px; }
QToolButton {
    background: rgba(255, 255, 255, 16);
    color: #d0d0e0;
    border: 1px solid #474761;
    border-radius: 7px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: 600;
}
QToolButton:hover { background: rgba(139, 92, 246, 70); border-color: #6d5bb0; }
QToolButton:checked { background: #6d5bb0; color: #ffffff; border-color: #8b5cf6; }
QToolButton#quit:hover { background: rgba(220, 60, 60, 160); border-color: #dc3c3c; }
QFrame#chip { border-radius: 7px; border: 1px solid rgba(255, 255, 255, 40); }
'''


class ControlBar(QtWidgets.QWidget):
    '''Compact bar: status, cover colour chips, lock/fullscreen/quit.'''

    def __init__(self, parent=None):
        super().__init__(parent)
        self.on_lock = None
        self.on_settings = None
        self.on_quit = None
        self.on_fullscreen = None

        self.setObjectName('bar')
        self.setFixedSize(560, 52)
        self.setStyleSheet(QSS)

        self._title = QtWidgets.QLabel('Music Visualizer')
        self._title.setObjectName('title')
        self._title.setFont(QtGui.QFont(FONT, 11, QtGui.QFont.Weight.DemiBold))

        self._chips = []
        chip_box = QtWidgets.QHBoxLayout()
        chip_box.setSpacing(4)
        for _ in range(5):
            chip = QtWidgets.QFrame()
            chip.setObjectName('chip')
            chip.setFixedSize(14, 14)
            self._chips.append(chip)

        self._status = QtWidgets.QLabel('device: --')
        self._status.setObjectName('status')
        self._status.setFont(QtGui.QFont(FONT, 8))

        self._pin = self._button('LOCK', 'Toggle mouse click-through', checkable=True)
        self._set = self._button('SET', 'Tuner and lyric sources')
        self._fs = self._button('FULL', 'Toggle fullscreen (ESC to exit)')
        self._quit = self._button('X', 'Quit', name='quit')

        self._pin.clicked.connect(self._lock_clicked)
        self._set.clicked.connect(self._settings_clicked)
        self._fs.clicked.connect(self._fs_clicked)
        self._quit.clicked.connect(self._quit_clicked)

        top = QtWidgets.QHBoxLayout()
        top.setContentsMargins(12, 6, 12, 2)
        top.setSpacing(8)
        top.addWidget(self._title)
        top.addStretch(1)
        for i, chip in enumerate(self._chips):
            top.addWidget(chip, 0, QtCore.Qt.AlignmentFlag.AlignVCenter)
        top.addSpacing(6)
        top.addWidget(self._pin)
        top.addWidget(self._set)
        top.addWidget(self._fs)
        top.addWidget(self._quit)

        bottom = QtWidgets.QHBoxLayout()
        bottom.setContentsMargins(14, 0, 12, 6)
        bottom.addWidget(self._status)
        bottom.addStretch(1)

        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addLayout(top)
        root.addLayout(bottom)

    def _lock_clicked(self, checked):
        if self.on_lock is not None:
            self.on_lock(checked)

    def _settings_clicked(self):
        if self.on_settings is not None:
            self.on_settings()

    def _fs_clicked(self):
        if self.on_fullscreen is not None:
            self.on_fullscreen()

    def _quit_clicked(self):
        if self.on_quit is not None:
            self.on_quit()

    def set_locked(self, locked):
        self._pin.blockSignals(True)
        self._pin.setChecked(bool(locked))
        self._pin.blockSignals(False)
        self._pin.setText('UNLOCK' if locked else 'LOCK')

    def set_fullscreen(self, on):
        self._fs.setText('WIN' if on else 'FULL')
        self._fs.setToolTip('Exit fullscreen (ESC)' if on
                            else 'Enter fullscreen (ESC to exit)')

    def set_status(self, device='', color_hex='', color_name=''):
        dev = device or '--'
        if len(dev) > 40:
            dev = dev[:39] + '~'
        parts = [dev]
        if color_name:
            parts.append(color_name)
        self._status.setText('  |  '.join(parts))
        if color_hex:
            style = ('background: %s; border-radius: 7px; '
                     'border: 1px solid rgba(255,255,255,40);') % color_hex
            for chip in self._chips:
                chip.setStyleSheet(style)

    def set_nowplaying(self, title, artist):
        t = (title or '').strip() or 'system audio'
        a = (artist or '').strip()
        text = t + (' — ' + a if a else '')
        self.set_status(device=text)

    def set_palette_preview(self, colors):
        for chip, hexc in zip(self._chips, colors):
            chip.setStyleSheet('background: %s; border-radius: 7px;'
                               'border: 1px solid rgba(255,255,255,40);' % hexc)

    def _button(self, text, tip, checkable=False, name=None):
        btn = QtWidgets.QToolButton(self)
        btn.setText(text)
        btn.setToolTip(tip)
        btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        btn.setCheckable(checkable)
        btn.setFixedHeight(26)
        btn.setFont(QtGui.QFont(FONT, 8, QtGui.QFont.Weight.DemiBold))
        if name:
            btn.setObjectName(name)
        return btn


# main.py historically imports widgets.TopBar
TopBar = ControlBar
