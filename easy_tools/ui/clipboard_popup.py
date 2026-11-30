"""隐私优先的剪贴板历史悬浮弹窗（纯内存、继承全局 CapturePrivacyFilter 防捕获保护）。"""

from __future__ import annotations

import time

from PySide6.QtCore import QEvent, QSize, Qt, Signal, Slot
from PySide6.QtWidgets import (QApplication, QDialog, QFrame, QHBoxLayout,
                               QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QMenu, QPushButton, QVBoxLayout)

from ..core import focus
from ..core.clipboard_history import ClipboardEntry, ClipboardHistoryService
from ..win32 import clipboard as clip
from ..win32 import input as winput
from . import icons, theme


def _relative_time(ts: float) -> str:
    delta = max(0, int(time.time() - ts))
    if delta < 10:
        return "刚刚"
    if delta < 60:
        return f"{delta} 秒前"
    if delta < 3600:
        return f"{delta // 60} 分钟前"
    return f"{delta // 3600} 小时前"


class ClipboardHistoryPopup(QDialog):
    """对标 Quicker 的剪贴板历史面板：搜索、置顶、纯文本粘贴、送入 AI 提问。"""

    ask_requested = Signal(str)
    changed_signal = Signal()

    def __init__(self, history: ClipboardHistoryService, store, parent=None) -> None:
        super().__init__(parent)
        self._history = history
        self._store = store
        self._pinned_only = False
        self.setWindowTitle("Easy-Tools · 剪贴板历史")
        self.setWindowFlags(Qt.Window | Qt.WindowStaysOnTopHint)
        self.resize(580, 560)
        self.setMinimumSize(480, 420)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        # ---- 顶栏
        header = QHBoxLayout()
        header.setSpacing(8)
        title = QLabel("剪贴板历史", self)
        title.setObjectName("SectionTitle")
        header.addWidget(title)

        badge = QLabel("纯内存 · 退出清空 · 防捕获", self)
        badge.setObjectName("PrivacyPill")
        header.addWidget(badge)
        header.addStretch(1)

        self.pause_btn = QPushButton("暂停监听", self)
        self.pause_btn.setCheckable(True)
        self.pause_btn.setObjectName("QuietButton")
        self.pause_btn.clicked.connect(self._toggle_pause)
        header.addWidget(self.pause_btn)

        clear_btn = QPushButton("清空", self)
        clear_btn.setObjectName("QuietButton")
        clear_btn.setToolTip("清空全部未置顶条目（按住 Shift 点击可连同置顶清空）")
        clear_btn.clicked.connect(self._clear_items)
        header.addWidget(clear_btn)
        root.addLayout(header)

        # ---- 搜索与筛选
        search_row = QHBoxLayout()
        search_row.setSpacing(8)
        self.search = QLineEdit(self)
        self.search.setPlaceholderText("搜索剪贴板正文或来源软件…（Enter 粘贴选中项，Esc 关闭）")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.refresh)
        self.search.installEventFilter(self)
        search_row.addWidget(self.search, 1)

        self.pin_filter = QPushButton("仅置顶", self)
        self.pin_filter.setCheckable(True)
        self.pin_filter.setObjectName("QuietButton")
        self.pin_filter.toggled.connect(self._set_pinned_only)
        search_row.addWidget(self.pin_filter)
        root.addLayout(search_row)

        # ---- 列表
        self.list = QListWidget(self)
        self.list.setWordWrap(True)
        self.list.setSpacing(3)
        self.list.itemDoubleClicked.connect(lambda _it: self.paste_selected())
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._context_menu)
        root.addWidget(self.list, 1)

        # ---- 底部操作条
        footer = QHBoxLayout()
        footer.setSpacing(8)
        self.info_label = QLabel("", self)
        self.info_label.setObjectName("HintLabel")
        footer.addWidget(self.info_label, 1)

        self.pin_btn = QPushButton("置顶/取消", self)
        self.pin_btn.clicked.connect(self.toggle_pin_selected)
        self.copy_btn = QPushButton("仅复制", self)
        self.copy_btn.clicked.connect(self.copy_selected)
        self.paste_btn = QPushButton("纯文本粘贴回原窗口", self)
        self.paste_btn.setObjectName("PrimaryButton")
        self.paste_btn.clicked.connect(self.paste_selected)
        for btn in (self.pin_btn, self.copy_btn, self.paste_btn):
            footer.addWidget(btn)
        root.addLayout(footer)

        self.changed_signal.connect(self.refresh, Qt.QueuedConnection)
        self._unsub = self._history.subscribe(lambda: self.changed_signal.emit())

    def open_popup(self) -> None:
        focus.remember()
        tname = self._store.section("panel", {}).get("theme", "light") if self._store else "light"
        self.setStyleSheet(theme.settings_qss(tname))
        self.refresh()
        self.show()
        self.raise_()
        self.activateWindow()
        self.search.setFocus()
        focus.register_our_window(int(self.winId()))

    def _set_pinned_only(self, on: bool) -> None:
        self._pinned_only = bool(on)
        self.refresh()

    def _toggle_pause(self, checked: bool) -> None:
        self._history.set_paused(bool(checked))
        self.pause_btn.setText("恢复监听" if checked else "暂停监听")
        self.refresh()

    def _clear_items(self) -> None:
        mods = QApplication.keyboardModifiers()
        keep_pinned = not bool(mods & Qt.ShiftModifier)
        self._history.clear(keep_pinned=keep_pinned)
        self.refresh()

    @Slot()
    def refresh(self) -> None:
        self.pause_btn.blockSignals(True)
        self.pause_btn.setChecked(self._history.paused)
        self.pause_btn.setText("恢复监听" if self._history.paused else "暂停监听")
        self.pause_btn.blockSignals(False)

        items = self._history.items(self.search.text(), pinned_only=self._pinned_only)
        self.list.clear()
        for entry in items:
            pin_mark = "★ " if entry.pinned else ""
            src = f" · {entry.source_app}" if entry.source_app else ""
            meta = f"{_relative_time(entry.created_at)}{src} · {entry.char_count} 字"
            it = QListWidgetItem(f"{pin_mark}{entry.preview}\n{meta}")
            it.setData(Qt.UserRole, entry.id)
            it.setToolTip(entry.text[:1500])
            it.setSizeHint(QSize(200, 56))
            self.list.addItem(it)
        if self.list.count():
            self.list.setCurrentRow(0)
        state = "已暂停" if self._history.paused else "跳过密码管理器"
        self.info_label.setText(f"共 {len(items)} 条 · {state}")

    def _current_entry(self) -> ClipboardEntry | None:
        it = self.list.currentItem()
        if it is None:
            return None
        return self._history.get(str(it.data(Qt.UserRole) or ""))

    def toggle_pin_selected(self) -> None:
        entry = self._current_entry()
        if entry:
            self._history.toggle_pin(entry.id)
            self.refresh()

    def copy_selected(self) -> None:
        entry = self._current_entry()
        if not entry:
            return
        clip.set_text(entry.text)
        self.info_label.setText("已复制到剪贴板")

    def paste_selected(self) -> None:
        entry = self._current_entry()
        if not entry:
            return
        text = entry.text
        self.hide()
        if focus.restore():
            winput.paste_text(text, restore_snapshot=None, restore=False)
        else:
            clip.set_text(text)

    def remove_selected(self) -> None:
        entry = self._current_entry()
        if entry:
            self._history.remove(entry.id)
            self.refresh()

    def _context_menu(self, pos) -> None:
        entry = self._current_entry()
        if not entry:
            return
        menu = QMenu(self)
        act_paste = menu.addAction("纯文本粘贴回原窗口")
        act_copy = menu.addAction("仅复制到剪贴板")
        act_pin = menu.addAction("取消置顶" if entry.pinned else "置顶保留")
        act_ask = menu.addAction("发送到 AI 提问")
        menu.addSeparator()
        act_del = menu.addAction("删除此条")
        chosen = menu.exec(self.list.mapToGlobal(pos))
        if chosen is act_paste:
            self.paste_selected()
        elif chosen is act_copy:
            self.copy_selected()
        elif chosen is act_pin:
            self.toggle_pin_selected()
        elif chosen is act_ask:
            self.hide()
            self.ask_requested.emit(entry.text)
        elif chosen is act_del:
            self.remove_selected()

    def eventFilter(self, obj, ev) -> bool:
        if obj is self.search and ev.type() == QEvent.KeyPress:
            key = ev.key()
            if key == Qt.Key_Escape:
                self.close()
                return True
            if key in (Qt.Key_Return, Qt.Key_Enter):
                self.paste_selected()
                return True
            if key == Qt.Key_Down and self.list.count():
                self.list.setCurrentRow((self.list.currentRow() + 1) % self.list.count())
                return True
            if key == Qt.Key_Up and self.list.count():
                self.list.setCurrentRow((self.list.currentRow() - 1) % self.list.count())
                return True
        return super().eventFilter(obj, ev)

    def keyPressEvent(self, ev) -> None:
        if ev.key() == Qt.Key_Escape:
            self.close()
            return
        if ev.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.paste_selected()
            return
        if ev.key() == Qt.Key_Delete:
            self.remove_selected()
            return
        super().keyPressEvent(ev)

    def closeEvent(self, ev) -> None:
        self.hide()
        ev.ignore()

    def shutdown(self) -> None:
        if self._unsub:
            self._unsub()
            self._unsub = None
        self.deleteLater()
