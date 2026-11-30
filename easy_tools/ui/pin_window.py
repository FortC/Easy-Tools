"""屏幕截图置顶贴图窗口（对标 Quicker / Snipaste 贴图，100% 受 CapturePrivacyFilter 保护）。

特点：
- 拖动任意位置移动、滚轮平滑缩放（30% ~ 350%）、右键调整透明度/复制图片/OCR提取文字/关闭；
- 双击或按 Esc 立即关闭并释放像素内存；
- 作为 Qt 顶层窗口由全局 CapturePrivacyFilter 自动应用 WDA_EXCLUDEFROMCAPTURE。
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QWidget


class PinnedImageWindow(QWidget):
    """悬浮置顶贴图窗体。"""

    ocr_requested = Signal(object)   # 发送 QImage 请求本地 OCR

    def __init__(self, image: QImage, global_pos: QPoint | None = None, parent=None) -> None:
        super().__init__(parent, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.setWindowTitle("Easy-Tools · 屏幕贴图")
        self._image = image.copy()
        self._base_pixmap = QPixmap.fromImage(self._image)
        self._scale = 1.0
        self._opacity = 1.0
        self._drag_offset: QPoint | None = None
        self._hovered = False

        self.setMouseTracking(True)
        self.setCursor(Qt.SizeAllCursor)
        self.setToolTip("拖动移动 · 滚轮缩放 · 右键菜单 · 双击/Esc 关闭")
        self._apply_scale(1.0)
        if global_pos is not None:
            self.move(global_pos)

    def _apply_scale(self, scale: float) -> None:
        self._scale = max(0.3, min(3.5, float(scale)))
        w = max(48, int(round(self._image.width() * self._scale)))
        h = max(48, int(round(self._image.height() * self._scale)))
        self.setFixedSize(w + 4, h + 4)
        self.update()

    def paintEvent(self, _ev) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        target = QRect(2, 2, self.width() - 4, self.height() - 4)
        p.drawPixmap(target, self._base_pixmap)
        border_color = QColor("#2563eb") if self._hovered else QColor(37, 99, 235, 160)
        p.setPen(QPen(border_color, 2))
        p.setBrush(Qt.NoBrush)
        p.drawRect(1, 1, self.width() - 2, self.height() - 2)
        if self._hovered:
            tag = f" {int(round(self._scale * 100))}% · 双击关闭 "
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(15, 23, 42, 195))
            fm = p.fontMetrics()
            tw = fm.horizontalAdvance(tag) + 8
            th = fm.height() + 4
            if tw + 8 < self.width() and th + 8 < self.height():
                p.drawRoundedRect(6, 6, tw, th, 5, 5)
                p.setPen(QColor("#f8fafc"))
                p.drawText(QRect(6, 6, tw, th), Qt.AlignCenter, tag)
        p.end()

    def enterEvent(self, ev) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(ev)

    def leaveEvent(self, ev) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(ev)

    def mousePressEvent(self, ev) -> None:
        if ev.button() == Qt.LeftButton:
            self._drag_offset = ev.globalPosition().toPoint() - self.frameGeometry().topLeft()
            ev.accept()
            return
        if ev.button() == Qt.RightButton:
            self._show_menu(ev.globalPosition().toPoint())
            ev.accept()
            return
        super().mousePressEvent(ev)

    def mouseMoveEvent(self, ev) -> None:
        if self._drag_offset is not None and (ev.buttons() & Qt.LeftButton):
            self.move(ev.globalPosition().toPoint() - self._drag_offset)
            ev.accept()
            return
        super().mouseMoveEvent(ev)

    def mouseReleaseEvent(self, ev) -> None:
        self._drag_offset = None
        super().mouseReleaseEvent(ev)

    def mouseDoubleClickEvent(self, ev) -> None:
        if ev.button() == Qt.LeftButton:
            self.close()
            ev.accept()
            return
        super().mouseDoubleClickEvent(ev)

    def wheelEvent(self, ev) -> None:
        delta = ev.angleDelta().y()
        if delta > 0:
            self._apply_scale(self._scale * 1.1)
        elif delta < 0:
            self._apply_scale(self._scale / 1.1)
        ev.accept()

    def keyPressEvent(self, ev) -> None:
        if ev.key() == Qt.Key_Escape:
            self.close()
            return
        super().keyPressEvent(ev)

    def _show_menu(self, pos: QPoint) -> None:
        menu = QMenu(self)
        act_copy = menu.addAction("复制贴图到剪贴板")
        act_ocr = menu.addAction("本机 OCR 提取文字")
        menu.addSeparator()
        act_reset = menu.addAction("恢复原始比例 (100%)")
        op_menu = menu.addMenu("不透明度")
        op_actions = {op_menu.addAction(f"{pct}%"): pct / 100.0 for pct in (100, 85, 70, 50)}
        menu.addSeparator()
        act_close = menu.addAction("关闭贴图 (Esc)")
        chosen = menu.exec(pos)
        if chosen is act_copy:
            QApplication.clipboard().setImage(self._image)
        elif chosen is act_ocr:
            self.ocr_requested.emit(self._image)
        elif chosen is act_reset:
            self._apply_scale(1.0)
        elif chosen in op_actions:
            self._opacity = op_actions[chosen]
            self.setWindowOpacity(self._opacity)
        elif chosen is act_close:
            self.close()
