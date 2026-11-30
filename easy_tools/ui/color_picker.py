"""屏幕吸管取色器（放大镜实时拾取 HEX / RGB / HSL，受全局 CapturePrivacyFilter 保护）。"""

from __future__ import annotations

import colorsys

from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QImage, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ..win32 import clipboard, gdi
from ..win32.window import monitor_rect_at_cursor


def format_color(r: int, g: int, b: int) -> dict[str, str]:
    h, l, s = colorsys.rgb_to_hls(r / 255.0, g / 255.0, b / 255.0)
    return {
        "hex": f"#{r:02X}{g:02X}{b:02X}",
        "rgb": f"rgb({r}, {g}, {b})",
        "hsl": f"hsl({round(h * 360)}, {round(s * 100)}%, {round(l * 100)}%)",
    }


class ColorPickerOverlay(QWidget):
    """全屏取色覆盖层：左键复制 HEX，按 R 复制 RGB，右键 / Esc 取消。"""

    picked = Signal(str)
    cancelled = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.setWindowTitle("Easy-Tools · 屏幕取色")

        scr = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        if scr is None:
            raise RuntimeError("没有可用的显示器")
        g = scr.geometry()
        px, py, pw, ph = monitor_rect_at_cursor()
        cap = gdi.capture_rect(px, py, pw, ph)
        if cap is None or cap.width <= 0 or cap.height <= 0:
            raise RuntimeError("屏幕抓取失败")
        self._img = QImage(cap.bgra, cap.width, cap.height, cap.width * 4, QImage.Format_RGB32).copy()
        self._scale_x = cap.width / max(1, g.width())
        self._scale_y = cap.height / max(1, g.height())
        self._cursor = self.mapFromGlobal(QCursor.pos())
        self.setGeometry(g)
        self._cursor = QCursor.pos() - g.topLeft()
        self.setCursor(Qt.CrossCursor)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)

    def start(self) -> None:
        self.show()
        self.raise_()
        self.activateWindow()
        self.setFocus(Qt.OtherFocusReason)

    def _pixel_at(self, pt: QPoint) -> tuple[int, int, QColor]:
        ix = max(0, min(self._img.width() - 1, int(round(pt.x() * self._scale_x))))
        iy = max(0, min(self._img.height() - 1, int(round(pt.y() * self._scale_y))))
        return ix, iy, self._img.pixelColor(ix, iy)

    def paintEvent(self, _ev) -> None:
        p = QPainter(self)
        p.drawImage(self.rect(), self._img)

        ix, iy, col = self._pixel_at(self._cursor)
        info = format_color(col.red(), col.green(), col.blue())

        # 11x11 像素放大镜卡片
        grid = 11
        cell = 11
        loupe_size = grid * cell
        card_w = max(loupe_size + 16, 178)
        card_h = loupe_size + 78
        lx = self._cursor.x() + 22
        ly = self._cursor.y() + 22
        if lx + card_w > self.width() - 8:
            lx = self._cursor.x() - card_w - 22
        if ly + card_h > self.height() - 8:
            ly = self._cursor.y() - card_h - 22
        lx = max(8, lx)
        ly = max(8, ly)

        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(QPen(QColor("#334155"), 1.5))
        p.setBrush(QColor(15, 23, 42, 238))
        p.drawRoundedRect(lx, ly, card_w, card_h, 12, 12)

        gx = lx + (card_w - loupe_size) // 2
        gy = ly + 10
        half = grid // 2
        p.setRenderHint(QPainter.Antialiasing, False)
        for dy in range(-half, half + 1):
            for dx in range(-half, half + 1):
                sx = max(0, min(self._img.width() - 1, ix + dx))
                sy = max(0, min(self._img.height() - 1, iy + dy))
                p.fillRect(gx + (dx + half) * cell, gy + (dy + half) * cell, cell, cell, self._img.pixelColor(sx, sy))
        p.setPen(QPen(QColor(255, 255, 255, 70), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRect(gx, gy, loupe_size, loupe_size)
        # 中心十字高亮框
        cx = gx + half * cell
        cy = gy + half * cell
        p.setPen(QPen(QColor("#ffffff"), 2))
        p.drawRect(cx, cy, cell, cell)
        p.setPen(QPen(QColor("#2563eb"), 1))
        p.drawRect(cx - 1, cy - 1, cell + 2, cell + 2)

        # 色块 + HEX / RGB 文本
        ty = gy + loupe_size + 10
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(QPen(QColor("#ffffff"), 1))
        p.setBrush(col)
        p.drawRoundedRect(lx + 12, ty + 2, 26, 26, 6, 6)

        p.setPen(QColor("#f8fafc"))
        font = p.font()
        font.setBold(True)
        font.setPointSize(10)
        p.setFont(font)
        p.drawText(lx + 46, ty + 14, info["hex"])

        font.setBold(False)
        font.setPointSize(8)
        p.setFont(font)
        p.setPen(QColor("#cbd5e1"))
        p.drawText(lx + 46, ty + 28, info["rgb"])
        p.drawText(lx + 12, ty + 48, "左键复制 HEX · R 复制 RGB · Esc 取消")
        p.end()

    def mouseMoveEvent(self, ev) -> None:
        self._cursor = ev.position().toPoint()
        self.update()

    def mousePressEvent(self, ev) -> None:
        if ev.button() == Qt.LeftButton:
            self._commit("hex")
            return
        if ev.button() == Qt.RightButton:
            self.cancelled.emit()
            self.close()

    def keyPressEvent(self, ev) -> None:
        if ev.key() == Qt.Key_Escape:
            self.cancelled.emit()
            self.close()
        elif ev.key() == Qt.Key_R:
            self._commit("rgb")
        elif ev.key() in (Qt.Key_H, Qt.Key_Return, Qt.Key_Enter):
            self._commit("hex")

    def _commit(self, kind: str) -> None:
        _ix, _iy, col = self._pixel_at(self._cursor)
        value = format_color(col.red(), col.green(), col.blue())[kind]
        clipboard.set_text(value)
        self.picked.emit(value)
        self.close()
