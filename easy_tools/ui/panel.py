"""中键呼出的现代网格动作面板（对标 Quicker 交互 + 最高优先级隐私保护）。

线程纪律：
全局钩子跑在自己的线程里，直接调 Qt 会炸。面板对外只暴露 PanelBridge 的
Signal，由 Qt.QueuedConnection 自动切回 GUI 线程。

核心交互升级（v0.5.0）：
- 顶部品牌栏：前台应用上下文标签 + 实时隐私防捕获徽章 + 钉住面板（Pin）+
  剪贴板历史入口 + 深浅主题切换 + 设置/关闭按钮；
- Spotlight 搜索框：支持中文拼音首字母模糊搜索（如 `jsb` -> 记事本）与
  内联安全数学计算器（输入 `128*3.5` 或 `=sqrt(144)`，按 Enter 复制结果）；
- 分类胶囊 Tab + 鼠标滚轮翻页 + 方向键 / Enter / 数字键 1-9 直达；
- 动作卡片支持分类语义色图标徽章、数字键角标、星标置顶、右键快捷菜单；
- 全程受全局 CapturePrivacyFilter 保护，绝不绕过或临时关闭隐私属性。
"""

from __future__ import annotations

import ctypes
import html
from typing import Dict, List, Optional

from PySide6.QtCore import (QEvent, QObject, QPoint, QRect, QSize, Qt, QTimer,
                            Signal, Slot)
from PySide6.QtGui import QCloseEvent, QColor, QFontMetrics, QKeyEvent, QMouseEvent, QWheelEvent
from PySide6.QtWidgets import (QApplication, QFrame, QGraphicsDropShadowEffect,
                               QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QMenu, QPushButton, QScrollArea, QSizePolicy,
                               QVBoxLayout, QWidget)

from ..core.app import AppService, PanelItem
from ..core.fuzzy import eval_quick_math
from ..core.log import get_logger
from . import icons, theme


log = get_logger("ui.panel")


class ActionPanel(QWidget):
    """动作面板本体。frameless + 置顶 + 不进任务栏，继承全局 CapturePrivacyFilter。"""

    activated = Signal(str)          # 动作 id
    closed = Signal()
    settings_requested = Signal()
    clipboard_requested = Signal()
    update_requested = Signal()
    theme_toggle_requested = Signal()

    def __init__(self, service: AppService, parent=None) -> None:
        self.service = service
        self._cells: List["_Cell"] = []
        self._groups: List[str] = []
        self._items: List[PanelItem] = []
        self._cached_groups: Optional[Dict[str, List[PanelItem]]] = None
        self._group_views = []
        self._empty_label = None
        self._rendered_groups = False
        self._selected = 0
        self._active_group = ""
        self._page = 0
        self._page_query = ""
        self._page_render_key = None
        self._mouse_pos: QPoint = QPoint(200, 200)
        self._pinned = False
        self._theme_name = "light"
        self._calc_value: Optional[str] = None
        self._tab_buttons: Dict[str, QPushButton] = {}

        super().__init__(parent)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setWindowTitle("Easy-Tools 动作面板")
        self.setFocusPolicy(Qt.StrongFocus)

        self._build()
        self.apply_config()

    # ------------------------------------------------------------ 构建
    @staticmethod
    def _tool_button(parent, icon_name: str, tooltip: str, checkable: bool = False,
                     color: str = "#64748b") -> QPushButton:
        b = QPushButton(parent)
        b.setObjectName("PanelToolButton")
        b.setToolTip(tooltip)
        b.setCheckable(checkable)
        b.setFocusPolicy(Qt.NoFocus)
        b.setCursor(Qt.PointingHandCursor)
        b.setFixedSize(26, 26)
        ic = icons.icon(icon_name, color, 14)
        if ic is not None:
            b.setIcon(ic)
            b.setIconSize(QSize(14, 14))
        return b

    def _build(self) -> None:
        root = self._root = QFrame(self)
        root.setObjectName("PanelRoot")
        outer = QVBoxLayout(root)
        outer.setContentsMargins(10, 10, 10, 9)
        outer.setSpacing(6)
        outer.setAlignment(Qt.AlignTop)

        shadow = QGraphicsDropShadowEffect(root)
        self._shadow = shadow
        shadow.setBlurRadius(36)
        shadow.setOffset(0, 8)
        shadow.setColor(QColor(15, 23, 42, 95))
        root.setGraphicsEffect(shadow)

        # ---- 顶栏：品牌 + 上下文徽章 + 隐私护盾 + 快捷工具
        header = QWidget(root)
        header.setObjectName("PanelHeader")
        header_lay = QHBoxLayout(header)
        header_lay.setContentsMargins(2, 0, 0, 0)
        header_lay.setSpacing(4)

        self._brand_icon = QLabel(header)
        self._brand_icon.setFixedSize(22, 22)
        self._brand_icon.setAlignment(Qt.AlignCenter)
        header_lay.addWidget(self._brand_icon)

        self.brand = QLabel("Easy-Tools", header)
        self.brand.setObjectName("PanelBrand")
        header_lay.addWidget(self.brand)

        self.context_badge = QLabel("公共区", header)
        self.context_badge.setObjectName("ContextBadge")
        self.context_badge.setMaximumWidth(104)
        header_lay.addWidget(self.context_badge)

        self.privacy_pill = QLabel("防捕获", header)
        self.privacy_pill.setObjectName("PrivacyPill")
        self.privacy_pill.setToolTip("隐私模式已开启：面板与对话框受 Windows 窗口捕获排除保护")
        header_lay.addWidget(self.privacy_pill)

        header_lay.addStretch(1)

        self.pin_btn = self._tool_button(header, "pin", "钉住面板（执行后不自动关闭）", checkable=True)
        self.pin_btn.toggled.connect(self._set_pinned)
        header_lay.addWidget(self.pin_btn)

        self.clip_btn = self._tool_button(header, "clipboard-list", "剪贴板历史（纯内存隐私保护）")
        self.clip_btn.clicked.connect(self._request_clipboard)
        header_lay.addWidget(self.clip_btn)

        self.theme_btn = self._tool_button(header, "moon", "切换浅色/深色主题")
        self.theme_btn.clicked.connect(self._request_theme_toggle)
        header_lay.addWidget(self.theme_btn)

        self.settings_btn = self._tool_button(header, "settings", "打开配置中心")
        self.settings_btn.clicked.connect(self._request_settings)
        header_lay.addWidget(self.settings_btn)

        self.close_btn = self._tool_button(header, "x", "关闭面板 (Esc)")
        self.close_btn.clicked.connect(self.close_panel)
        header_lay.addWidget(self.close_btn)
        outer.addWidget(header)

        # ---- 搜索框（支持拼音首字母 + 内联数学计算）
        self.search = QLineEdit(root)
        self.search.setFixedHeight(36)
        self.search.setPlaceholderText("搜索动作 / 拼音首字母 / 输入算式如 128*3.5…")
        self.search.setClearButtonEnabled(True)
        self.search.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.search.installEventFilter(self)
        self.search.textChanged.connect(self._refresh)
        self.search.returnPressed.connect(self._activate_selected)
        outer.addWidget(self.search)

        # ---- 分类胶囊栏
        self.tab_host = QWidget(root)
        self.tab_layout = QGridLayout(self.tab_host)
        self.tab_layout.setContentsMargins(0, 0, 0, 0)
        self.tab_layout.setSpacing(5)
        self.tab_host.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        outer.addWidget(self.tab_host)

        # ---- 动作网格视口
        self.scroll = QScrollArea(root)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.body = QWidget(self.scroll)
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(0, 2, 2, 2)
        self.body_layout.setSpacing(4)
        self.body_layout.addStretch(1)
        self.scroll.setWidget(self.body)
        outer.addWidget(self.scroll, 1)

        # ---- 分页栏
        self.pager = QWidget(root)
        paging = QHBoxLayout(self.pager)
        paging.setContentsMargins(0, 2, 0, 0)
        paging.setSpacing(6)
        self.prev_btn = QPushButton("‹ 上一页")
        self.prev_btn.setObjectName("PagerButton")
        self.prev_btn.setFocusPolicy(Qt.NoFocus)
        self.prev_btn.setCursor(Qt.PointingHandCursor)
        self.next_btn = QPushButton("下一页 ›")
        self.next_btn.setObjectName("PagerButton")
        self.next_btn.setFocusPolicy(Qt.NoFocus)
        self.next_btn.setCursor(Qt.PointingHandCursor)
        self.page_label = QLabel()
        self.page_label.setAlignment(Qt.AlignCenter)
        self.page_label.setObjectName("SearchHint")
        self.prev_btn.clicked.connect(lambda: self._change_page(-1))
        self.next_btn.clicked.connect(lambda: self._change_page(1))
        paging.addWidget(self.prev_btn)
        paging.addWidget(self.page_label, 1)
        paging.addWidget(self.next_btn)
        outer.addWidget(self.pager)

        # ---- 底部：内联算式预览 / 状态提示 / 灰度更新徽章
        footer_row = QHBoxLayout()
        footer_row.setContentsMargins(2, 0, 2, 0)
        footer_row.setSpacing(6)
        self.hint = QLabel("公共操作区 + 当前上下文专属动作", root)
        self.hint.setObjectName("SearchHint")
        self.hint.setMaximumHeight(32)
        footer_row.addWidget(self.hint, 1)

        self.update_pill = QPushButton("", root)
        self.update_pill.setObjectName("UpdatePill")
        self.update_pill.setCursor(Qt.PointingHandCursor)
        self.update_pill.setFocusPolicy(Qt.NoFocus)
        self.update_pill.clicked.connect(self._request_update)
        self.update_pill.hide()
        footer_row.addWidget(self.update_pill)
        outer.addLayout(footer_row)

        self.setLayout(QVBoxLayout())
        lay = self.layout()
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(root)

    # ------------------------------------------------------------ 配置与样式
    def _refresh_header_chrome(self, p: dict) -> None:
        is_dark = p.get("mode") == "dark"
        dim = p["text_dim"]
        brand_pm = icons.pixmap("zap", 14, "#ffffff")
        if brand_pm is not None:
            self._brand_icon.setPixmap(brand_pm)
        self._brand_icon.setStyleSheet(
            f"background:{p['accent']};border-radius:6px;"
        )
        for btn, name in (
            (self.pin_btn, "pin"),
            (self.clip_btn, "clipboard-list"),
            (self.theme_btn, "sun" if is_dark else "moon"),
            (self.settings_btn, "settings"),
            (self.close_btn, "x"),
        ):
            ic = icons.icon(name, p["accent"] if (btn is self.pin_btn and self._pinned) else dim, 15)
            if ic is not None:
                btn.setIcon(ic)

        priv_on = bool(self.service.store.section("privacy", {}).get("exclude_from_capture", True))
        self.privacy_pill.setText("防捕获" if priv_on else "隐私关")
        self.privacy_pill.setProperty("active", "true" if priv_on else "false")
        self.privacy_pill.style().unpolish(self.privacy_pill)
        self.privacy_pill.style().polish(self.privacy_pill)

        upd = getattr(self.service, "available_update", None)
        if isinstance(upd, dict) and upd.get("version"):
            self.update_pill.setText(f"新版本 v{upd['version']}")
            self.update_pill.setToolTip("发现可安装的灰度新版本，点击前往更新")
            self.update_pill.show()
        else:
            self.update_pill.hide()

    def apply_config(self) -> None:
        self._shadow.setEnabled(not self.service.store.section("performance", {}).get("reduce_effects", True))
        cfg = self.service.store.section("panel", {})
        self._theme_name = theme.resolve_theme_name(cfg.get("theme", "light"))
        p = theme.palette(self._theme_name)
        self._palette = p
        self._accent = p["accent"]
        self._text_dim = p["text_dim"]
        self.setStyleSheet(theme.qss(p))
        self._refresh_header_chrome(p)
        self.setWindowOpacity(float(cfg.get("opacity", 0.98)))
        self.search.setVisible(bool(cfg.get("show_search", True)))
        self._cols = max(1, int(cfg.get("columns", 5)))
        self._cell_w = max(48, int(cfg.get("cell_width", 88)))
        self._cell_h = max(40, int(cfg.get("cell_height", 72)))
        self.scroll.setMinimumWidth(self._cols * self._cell_w + (self._cols - 1) * 5 + 4)
        self._show_groups = bool(cfg.get("show_groups", True))
        self._max_rows = max(1, int(cfg.get("max_rows", 4)))
        self._show_icon = bool(cfg.get("show_icon", True))
        self._offset = int(cfg.get("cursor_offset", 16))
        self._flip = bool(cfg.get("flip_at_edges", True))
        self._tabbed = cfg.get("display_mode", "tabs") == "tabs"
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff if self._tabbed else Qt.ScrollBarAsNeeded)
        self.tab_host.setVisible(self._tabbed)
        self._cached_groups = self._collect()
        self._active_group = next(iter(self._cached_groups), "")
        self._page = 0
        self._page_render_key = None
        self._rebuild_tabs()
        self._rendered_groups = False
        self._refresh()

    # ------------------------------------------------------------ 面板打开
    def open_at(self, x: int, y: int) -> None:
        """在屏幕坐标 (x,y) 附近弹出。必须在 GUI 线程调用。"""
        from ..core import focus
        focus.remember()
        self.service.refresh_context()
        self._mouse_pos = QPoint(x, y)
        self.apply_config()
        self.search.clear()
        self._selected = 0
        self._ocr_polls_left = self._OCR_POLL_LIMIT
        self._position(x, y)
        if self.isMinimized():
            self.showNormal()
        self.show()
        self.raise_()
        self.activateWindow()
        self.setFocus(Qt.OtherFocusReason)
        self.search.setFocus(Qt.OtherFocusReason)
        from ..core import focus as _focus
        _focus.register_our_window(int(self.winId()))
        QTimer.singleShot(0, self._reclaim_focus)

        if self.service.ocr.status().get("enabled"):
            QTimer.singleShot(120, self._poll_ocr)

    def _reclaim_focus(self) -> None:
        if self.isVisible():
            self.activateWindow()
            self.raise_()
            self.search.setFocus(Qt.OtherFocusReason)

    _OCR_POLL_LIMIT = 8

    def _poll_ocr(self) -> None:
        if not self.isVisible():
            return
        cfg = self.service.store.section("ocr", {})
        ttl = int(cfg.get("debounce_ms", 300)) + int(cfg.get("cache_ttl_ms", 5000))
        text = self.service.ocr.cached_text(ttl)
        if text and text != self.service.resolver.current().ocr_text:
            self.service.resolver.update_ocr(text, self.service.ocr.status().get("backend", "none"))
            self._cached_groups = self._collect()
            self._rendered_groups = False
            self._page_render_key = None
            self._rebuild_tabs()
            self._refresh()
        self._ocr_polls_left = getattr(self, "_ocr_polls_left", self._OCR_POLL_LIMIT) - 1
        if self._ocr_polls_left > 0:
            QTimer.singleShot(200, self._poll_ocr)

    def _dpr_at(self, x: int, y: int) -> float:
        from PySide6.QtGui import QGuiApplication
        try:
            for scr in QGuiApplication.screens():
                dpr = float(scr.devicePixelRatio()) or 1.0
                g = scr.geometry()
                if (g.x() * dpr <= x < (g.x() + g.width()) * dpr
                        and g.y() * dpr <= y < (g.y() + g.height()) * dpr):
                    return dpr
            scr = QGuiApplication.primaryScreen()
            return (float(scr.devicePixelRatio()) or 1.0) if scr else 1.0
        except Exception:
            return 1.0

    def _work_area_at(self, x: int, y: int) -> tuple[int, int, int, int]:
        try:
            from ..win32 import window as w32
            return w32.monitor_work_area_at(x, y)
        except Exception:
            try:
                from PySide6.QtGui import QGuiApplication
                dpr = self._dpr_at(x, y)
                screen = QGuiApplication.screenAt(QPoint(round(x / dpr), round(y / dpr)))
                if screen is None:
                    screen = QGuiApplication.primaryScreen()
                if screen is not None:
                    area = screen.availableGeometry()
                    return (round(area.x() * dpr), round(area.y() * dpr),
                            round(area.width() * dpr), round(area.height() * dpr))
            except Exception:
                pass
            try:
                from ..win32 import window as w32
                return w32.virtual_screen()
            except Exception:
                return (0, 0, 1920, 1080)

    def _position(self, x: int, y: int) -> None:
        self.body_layout.activate()
        self.body.updateGeometry()
        self._root.layout().invalidate()
        self._root.layout().activate()
        self._root.updateGeometry()
        self.layout().invalidate()
        self.layout().activate()
        self.adjustSize()
        self.layout().activate()
        self._root.layout().activate()
        self._root.update()
        dpr = self._dpr_at(x, y)
        w, h = int(self.width() * dpr), int(self.height() * dpr)
        vl, vt, vw, vh = self._work_area_at(x, y)
        vr, vb = vl + vw, vt + vh
        off = int(self._offset * dpr)
        right_space = vr - (x + off)
        left_space = x - off - vl
        if x + off + w <= vr or not self._flip:
            px = x + off
        elif self._flip and x - off - w >= vl:
            px = x - off - w
        else:
            px = x + off if right_space >= left_space else x - off - w
        below_space = vb - (y + off)
        above_space = y - off - vt
        if y + off + h <= vb:
            py = y + off
        elif y - off - h >= vt:
            py = y - off - h
        else:
            py = y + off if below_space >= above_space else y - off - h
        px = max(vl + 2, min(px, vr - w - 2))
        py = max(vt + 2, min(py, vb - h - 2))
        self.move(round(px / dpr), round(py / dpr))

    def close_if_outside(self, px: int, py: int) -> None:
        if not self.isVisible() or self._pinned:
            return
        from ..win32 import api
        r = api.RECT()
        if api.user32.GetWindowRect(int(self.winId()), ctypes.byref(r)):
            inside = (r.left <= px < r.right) and (r.top <= py < r.bottom)
            if not inside:
                self.close_panel()

    # ------------------------------------------------------------ 内容
    def _collect(self) -> Dict[str, List[PanelItem]]:
        snap = self.service.panel_snapshot()
        groups: Dict[str, List[PanelItem]] = {}
        for name, items in (snap.get("public") or {}).items():
            groups[name] = list(items)
        for name, items in (snap.get("context") or {}).items():
            key = "▸ " + name
            groups[key] = list(items)
        fg = (snap.get("window") or {}).get("process") or ""
        ctx = [k[2:] for k in groups if k.startswith("▸ ")]
        self._fg_process = fg
        self._ctx_names = ctx
        if ctx:
            badge_text = f"{ctx[0]}"
        elif fg:
            badge_text = fg
        else:
            badge_text = "公共区"
        self.context_badge.setText(
            QFontMetrics(self.context_badge.font()).elidedText(badge_text, Qt.ElideRight, 92)
        )
        self.context_badge.setToolTip(
            f"当前前台：{fg or '桌面'}\n专属规则：{'、'.join(ctx) if ctx else '无（显示公共区）'}"
        )
        self._update_hint_text()

        order = self.service.store.section("panel", {}).get("group_order", [])
        ranks = {name: i for i, name in enumerate(order)}

        def group_rank(name):
            private = name.startswith("▸ ")
            pinned_grp = name == "常用置顶"
            configured_name = name if name in ranks else (name[2:] if private else name)
            return (0 if private else (1 if pinned_grp else 2), ranks.get(configured_name, len(ranks)), name)

        return dict(sorted(groups.items(), key=lambda pair: group_rank(pair[0])))

    def _update_hint_text(self) -> None:
        if self._calc_value is not None:
            self.hint.setText(
                f'<span style="color:{self._accent};font-weight:700">= {html.escape(self._calc_value)}</span>'
                f' &nbsp;<span style="color:{self._text_dim}">按 Enter 直接复制计算结果</span>'
            )
            return
        fg = getattr(self, "_fg_process", "")
        ctx = getattr(self, "_ctx_names", [])
        pin_tip = " · 已钉住" if self._pinned else ""
        if ctx:
            self.hint.setText(
                f'<span style="color:{self._accent};font-weight:600">{html.escape(fg or "-")}</span>'
                f' · 专属：{"、".join(html.escape(c) for c in ctx)}{pin_tip}<br>'
                f'<span style="color:{self._text_dim};font-size:10px">'
                '1-9 直达 · 滚轮翻页 · 右键卡片置顶 · Esc 关闭</span>'
            )
        else:
            self.hint.setText(
                f'<span style="color:{self._accent};font-weight:600">{html.escape(fg or "公共操作区")}</span>{pin_tip}<br>'
                f'<span style="color:{self._text_dim};font-size:10px">'
                '1-9 直达 · 拼音搜索 · 右键卡片置顶 · 滚轮翻页</span>'
            )

    def _rebuild_tabs(self):
        while self.tab_layout.count():
            w = self.tab_layout.takeAt(0).widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        self._tab_buttons = {}
        width = self._cols * self._cell_w + (self._cols - 1) * 5 + 4
        self.tab_host.setFixedWidth(width)
        tab_cols = max(1, min(4, width // 108))
        rows_count = 0
        for i, (name, items) in enumerate((self._cached_groups or {}).items()):
            button = QPushButton(name, self.tab_host)
            button.setObjectName("CategoryTab")
            button.setProperty("context", "true" if name.startswith("▸ ") else "false")
            button.setCheckable(True)
            button.setFocusPolicy(Qt.NoFocus)
            button.setCursor(Qt.PointingHandCursor)
            button.setFixedWidth((width - (tab_cols - 1) * 5) // tab_cols)
            button.setFixedHeight(28)
            button.ensurePolished()
            button.setText(QFontMetrics(button.font()).elidedText(name, Qt.ElideRight, button.width() - 14))
            button.setToolTip("%s · %d 个动作" % (name, len(items)))
            button.clicked.connect(lambda checked=False, n=name: self._choose_group(n))
            r, c = i // tab_cols, i % tab_cols
            rows_count = max(rows_count, r + 1)
            self.tab_layout.addWidget(button, r, c)
            button.show()
            self._tab_buttons[name] = button
        self.tab_layout.invalidate()
        self.tab_layout.activate()
        expected_h = (rows_count * 28 + max(0, rows_count - 1) * 5) if rows_count else 0
        self.tab_host.setFixedHeight(max(expected_h, self.tab_layout.sizeHint().height()))

    def _choose_group(self, name):
        self._active_group = name
        self._page = 0
        self._selected = 0
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self._calc_value = None
        self._update_hint_text()
        self._refresh()
        self.search.setFocus()

    def _change_page(self, delta):
        self._page += delta
        self._selected = 0
        self._refresh()

    def _search_items(self, groups: Dict[str, List[PanelItem]], keyword: str) -> List[PanelItem]:
        """跨全部分组模糊 + 拼音首字母检索，自动去重并按匹配度排序。"""
        seen = set()
        scored = []
        for values in groups.values():
            for item in values:
                if item.action_id in seen:
                    continue
                score = item.match_score(keyword)
                if score > 0:
                    seen.add(item.action_id)
                    scored.append((score + (15 if item.favorite else 0), item))
        scored.sort(key=lambda pair: -pair[0])
        return [item for _s, item in scored]

    def _refresh_tabs(self):
        groups = self._cached_groups or {}
        if self._active_group not in groups:
            self._active_group = next(iter(groups), "")
        raw_query = self.search.text().strip()
        keyword = raw_query.lower()
        self._calc_value = eval_quick_math(raw_query)
        self._update_hint_text()

        query = (keyword, self._active_group)
        if query != self._page_query:
            self._page = 0
            self._page_query = query
        for name, button in self._tab_buttons.items():
            button.setChecked(not keyword and name == self._active_group)
        items = self._search_items(groups, keyword) if keyword else groups.get(self._active_group, [])
        dpr = self._dpr_at(self._mouse_pos.x(), self._mouse_pos.y())
        work_area = self._work_area_at(self._mouse_pos.x(), self._mouse_pos.y())
        available = max(1, round(work_area[3] / dpr))
        tab_rows = self.tab_layout.rowCount()
        rows = max(1, min(self._max_rows, (available - 260 - tab_rows * 38) // (self._cell_h + 5)))
        largest = max((len(values) for values in groups.values()), default=0)
        rows = min(rows, max(1, (largest + self._cols - 1) // self._cols))
        capacity = rows * self._cols
        pages = max(1, (len(items) + capacity - 1) // capacity)
        self._page = max(0, min(self._page, pages - 1))
        selected = items[self._page * capacity:(self._page + 1) * capacity]
        render_key = (
            tuple((x.action_id, x.name, x.icon, x.favorite, x.group, x.zone) for x in selected),
            self._cols, self._cell_w, self._cell_h, self._show_icon, self._theme_name,
        )
        if render_key != self._page_render_key:
            self._build_group_views({"": selected})
            self._page_render_key = render_key
        self._cells = [cell for v in self._group_views for cell, _item in v["cells"]]
        self._items = selected
        for v in self._group_views:
            if v["title"] is not None:
                v["title"].hide()
        self._empty_label.setVisible(not selected)
        self.scroll.setFixedHeight(rows * (self._cell_h + 5) + 6)
        self.pager.setVisible(True)
        self.pager.setFixedHeight(self.pager.sizeHint().height())
        self.prev_btn.setEnabled(self._page > 0)
        self.next_btn.setEnabled(self._page + 1 < pages)
        self.page_label.setText(("搜索 · " if keyword else "") + "%d 个动作 · %d / %d 页" % (len(items), self._page + 1, pages))
        if self._selected >= len(self._cells):
            self._selected = 0
        self._paint_selection()
        self._position(self._mouse_pos.x(), self._mouse_pos.y())

    def _refresh(self) -> None:
        if self._tabbed:
            self._refresh_tabs()
            return
        self.pager.hide()
        raw_query = self.search.text().strip()
        keyword = raw_query.lower()
        self._calc_value = eval_quick_math(raw_query)
        self._update_hint_text()

        dpr = self._dpr_at(self._mouse_pos.x(), self._mouse_pos.y())
        work_area = self._work_area_at(self._mouse_pos.x(), self._mouse_pos.y())
        available = max(1, round(work_area[3] / dpr))
        self.scroll.setFixedHeight(min(self._max_rows * (self._cell_h + 5), max(80, available - 220)))
        if self._cached_groups is None:
            self._cached_groups = self._collect()
        if not self._rendered_groups:
            self._build_group_views(self._cached_groups)

        self._cells = []
        self._items = []
        for view in self._group_views:
            visible = []
            for cell, item in view["cells"]:
                show = item.matches(keyword)
                cell.setVisible(show)
                if show:
                    visible.append((cell, item))
                    self._cells.append(cell)
                    self._items.append(item)
            for i, (cell, _item) in enumerate(visible):
                view["host"].layout().addWidget(cell, i // self._cols, i % self._cols)
            show_group = bool(visible)
            if view["title"] is not None:
                view["title"].setVisible(show_group and self._show_groups and not keyword)
            view["host"].setVisible(show_group)
        if self._empty_label is not None:
            self._empty_label.setVisible(not self._cells)
        if self._selected >= len(self._cells):
            self._selected = 0
        self._paint_selection()
        self._position(self._mouse_pos.x(), self._mouse_pos.y())

    def _build_group_views(self, groups: Dict[str, List[PanelItem]]) -> None:
        while self.body_layout.count():
            item = self.body_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        self._group_views = []
        self._empty_label = None

        global_idx = 0
        for gname, items in groups.items():
            if not items:
                continue
            title = None
            if self._show_groups and gname:
                title = QLabel(
                    '<span style="color:%s">▌</span>&nbsp;%s'
                    % (self._accent, html.escape(gname)), self.body)
                title.setObjectName("GroupTitle")
                self.body_layout.addWidget(title)
            grid_host = QWidget(self.body)
            grid = QGridLayout(grid_host)
            grid.setContentsMargins(0, 0, 0, 0)
            grid.setSpacing(5)
            grid.setAlignment(Qt.AlignLeft | Qt.AlignTop)
            group_cells = []
            for i, item in enumerate(items):
                hotkey_hint = str(global_idx + 1) if global_idx < 9 else ""
                global_idx += 1
                cell = _Cell(item, self._cell_w, self._cell_h, self._show_icon,
                             theme_name=self._theme_name, hotkey_hint=hotkey_hint)
                cell.clicked.connect(self._activate)
                cell.context_requested.connect(self._show_cell_menu)
                grid.addWidget(cell, i // self._cols, i % self._cols)
                group_cells.append((cell, item))
            for c in range(self._cols):
                grid.setColumnStretch(c, 0)
                grid.setColumnMinimumWidth(c, self._cell_w)
            grid_host.setFixedWidth(self._cols * self._cell_w + (self._cols - 1) * 5)
            self.body_layout.addWidget(grid_host, 0, Qt.AlignLeft)
            self._group_views.append({"title": title, "host": grid_host, "cells": group_cells})
        self._empty_label = QLabel("没有匹配的动作（支持拼音首字母或算式如 128*3.5）", self.body)
        self._empty_label.setObjectName("GroupTitle")
        self._empty_label.setWordWrap(True)
        self.body_layout.addWidget(self._empty_label)
        self.body_layout.addStretch(1)
        self._rendered_groups = True

    def _paint_selection(self) -> None:
        for i, c in enumerate(self._cells):
            on = i == self._selected
            if c.property("selected") != ("true" if on else "false"):
                c.set_selected(on)

    # ------------------------------------------------------------ 右键卡片菜单
    def _show_cell_menu(self, item: PanelItem, global_pos: QPoint) -> None:
        menu = QMenu(self)
        act_run = menu.addAction("立即执行")
        act_fav = menu.addAction("取消常用置顶" if item.favorite else "置顶到「常用置顶」")
        menu.addSeparator()
        act_edit = menu.addAction("在配置中心管理动作…")
        chosen = menu.exec(global_pos)
        if chosen is act_run:
            self._activate(item.action_id)
        elif chosen is act_fav:
            if hasattr(self.service, "toggle_favorite"):
                self.service.toggle_favorite(item.action_id)
                self._cached_groups = self._collect()
                self._page_render_key = None
                self._rendered_groups = False
                self._rebuild_tabs()
                self._refresh()
        elif chosen is act_edit:
            self._request_settings()

    # ------------------------------------------------------------ 事件
    def _set_pinned(self, on: bool) -> None:
        self._pinned = bool(on)
        self._refresh_header_chrome(getattr(self, "_palette", theme.palette(self._theme_name)))
        self._update_hint_text()

    def _activate(self, action_id: str) -> None:
        self.activated.emit(action_id)
        if not self._pinned:
            self.close_panel()

    def _activate_selected(self) -> None:
        if self._calc_value is not None and not self._cells:
            from ..win32 import clipboard as clip
            clip.set_text(self._calc_value)
            if not self._pinned:
                self.close_panel()
            return
        if self._calc_value is not None and self.search.text().strip().startswith("="):
            from ..win32 import clipboard as clip
            clip.set_text(self._calc_value)
            if not self._pinned:
                self.close_panel()
            return
        if 0 <= self._selected < len(self._cells):
            self._activate(self._items[self._selected].action_id)

    def wheelEvent(self, ev: QWheelEvent) -> None:
        if self._tabbed:
            dy = ev.angleDelta().y()
            if dy > 0 and self.prev_btn.isEnabled():
                self._change_page(-1)
                ev.accept()
                return
            if dy < 0 and self.next_btn.isEnabled():
                self._change_page(1)
                ev.accept()
                return
        super().wheelEvent(ev)

    def eventFilter(self, obj, ev) -> bool:
        if obj is self.search and ev.type() == QEvent.Type.KeyPress:
            key = ev.key()
            if key == Qt.Key_Escape:
                self.close_panel()
                return True
            if key in (Qt.Key_Down, Qt.Key_Up) and self._cells:
                step = 1 if key == Qt.Key_Down else -1
                self._selected = (self._selected + step) % len(self._cells)
                self._paint_selection()
                return True
            if self._tabbed and key in (Qt.Key_PageUp, Qt.Key_PageDown):
                self._change_page(-1 if key == Qt.Key_PageUp else 1)
                return True
        return False

    def keyPressEvent(self, ev: QKeyEvent) -> None:
        key = ev.key()
        if self._tabbed and key in (Qt.Key_PageUp, Qt.Key_PageDown):
            self._change_page(-1 if key == Qt.Key_PageUp else 1)
            return
        if key == Qt.Key_Escape:
            self.close_panel()
            return
        if key == Qt.Key_Return or key == Qt.Key_Enter:
            self._activate_selected()
            return
        if key in (Qt.Key_Down, Qt.Key_Right, Qt.Key_Tab) and self._cells:
            self._selected = (self._selected + 1) % len(self._cells)
            self._paint_selection()
            return
        if key in (Qt.Key_Up, Qt.Key_Left, Qt.Key_Backtab) and self._cells:
            self._selected = (self._selected - 1) % len(self._cells)
            self._paint_selection()
            return
        if Qt.Key_1 <= key <= Qt.Key_9 and self._cells:
            idx = key - Qt.Key_1
            if 0 <= idx < len(self._cells):
                self._activate(self._items[idx].action_id)
                return
        super().keyPressEvent(ev)

    def close_panel(self) -> None:
        self.hide()
        log.info("面板已关闭")
        self.closed.emit()

    def _request_settings(self) -> None:
        self.close_panel()
        self.settings_requested.emit()

    def _request_clipboard(self) -> None:
        if not self._pinned:
            self.close_panel()
        self.clipboard_requested.emit()

    def _request_update(self) -> None:
        self.close_panel()
        self.update_requested.emit()

    def _request_theme_toggle(self) -> None:
        self.theme_toggle_requested.emit()

    def closeEvent(self, ev: QCloseEvent) -> None:
        self.close_panel()
        ev.accept()


_ICON_BADGE_SIZE = 34


class _Cell(QFrame):
    """单个现代动作卡片：柔和分类语义图标徽章 + 数字快捷键角标 + 星标。"""

    clicked = Signal(str)
    context_requested = Signal(object, QPoint)

    def __init__(self, item: PanelItem, w: int, h: int, show_icon: bool,
                 theme_name: str = "light", hotkey_hint: str = "", parent=None) -> None:
        super().__init__(parent)
        self._id = item.action_id
        self._item = item
        self.setObjectName("Cell")
        self.setFixedSize(w, h)
        self.setCursor(Qt.PointingHandCursor)
        fav_tip = " ★常用置顶" if item.favorite else ""
        self.setToolTip("%s ｜ %s%s\n右键可置顶或编辑" % (item.name, item.group, fav_tip))

        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 6, 4, 5)
        lay.setSpacing(4)
        lay.setAlignment(Qt.AlignCenter)

        if show_icon:
            fg, bg = theme.category_accent(item.group, item.zone, theme_name)
            ic = QLabel(self)
            ic.setObjectName("CellIcon")
            ic.setAlignment(Qt.AlignCenter)
            ic.setFixedSize(_ICON_BADGE_SIZE, _ICON_BADGE_SIZE)
            ic.setStyleSheet(f"background:{bg};border-radius:9px;")
            pm = icons.pixmap(item.icon, 19, fg)
            if pm is not None:
                ic.setPixmap(pm)
            else:
                ic.setText(item.icon)
            lay.addWidget(ic, 0, Qt.AlignHCenter)

        nm = QLabel(self)
        nm.setObjectName("CellName")
        nm.setAlignment(Qt.AlignCenter)
        nm.setWordWrap(False)
        nm.setTextFormat(Qt.PlainText)
        lay.addWidget(nm)
        nm.ensurePolished()
        avail = max(12, w - 10)
        nm.setText(QFontMetrics(nm.font()).elidedText(item.name, Qt.ElideRight, avail))
        nm.setToolTip(self.toolTip())

        if hotkey_hint:
            cap = QLabel(hotkey_hint, self)
            cap.setObjectName("CellKeycap")
            cap.setAlignment(Qt.AlignCenter)
            cap.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            cap.setFixedSize(16, 15)
            cap.move(w - 20, 4)

        if item.favorite:
            star = QLabel("★", self)
            star.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            star.setStyleSheet("background:transparent;color:#f59e0b;font-size:10px;font-weight:700;")
            star.adjustSize()
            star.move(5, 3)

    @property
    def action_id(self) -> str:
        return self._id

    def set_selected(self, on: bool) -> None:
        self.setProperty("selected", "true" if on else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def mousePressEvent(self, ev: QMouseEvent) -> None:
        if ev.button() == Qt.LeftButton:
            self.clicked.emit(self._id)
        elif ev.button() == Qt.RightButton:
            self.context_requested.emit(self._item, ev.globalPosition().toPoint())
            ev.accept()
            return
        super().mousePressEvent(ev)


class PanelBridge(QObject):
    """把非 GUI 线程的调用安全地搬到 GUI 线程。"""

    request_settings = Signal()
    request_update_page = Signal()
    request_open = Signal(int, int)
    request_notify = Signal(str, str)      # 任意线程 → GUI：托盘提示
    request_capture = Signal(bool, bool, bool)   # 任意线程 → GUI：发起截图
    request_pin_capture = Signal()               # 任意线程 → GUI：发起贴图截图
    request_color_picker = Signal()              # 任意线程 → GUI：发起屏幕取色
    request_clipboard_history = Signal()         # 任意线程 → GUI：打开剪贴板历史
    request_toggle_theme = Signal()              # 任意线程 → GUI：切换深浅主题
    request_model_question = Signal(str, bool)   # 任意线程 → GUI：本机模型提问
    model_answer_ready = Signal(str, str, str)   # 问题/OCR、答案、来源
    request_close = Signal(int, int)     # 外部点击（物理坐标）→ 判断关闭
    request_toggle = Signal(int, int)    # 中键再次按下 → 切换面板

    def __init__(self, panel: ActionPanel) -> None:
        super().__init__()
        self._panel = panel
        self.request_open.connect(self._on_open, Qt.QueuedConnection)
        self.request_close.connect(self._panel.close_if_outside, Qt.QueuedConnection)
        self.request_toggle.connect(self._on_toggle, Qt.QueuedConnection)

    def toggle_at(self, x: int, y: int) -> None:
        self.request_toggle.emit(int(x), int(y))

    def notify(self, level: str, message: str) -> None:
        self.request_notify.emit(str(level), str(message))

    @Slot(int, int)
    def _on_toggle(self, x: int, y: int) -> None:
        modal = QApplication.activeModalWidget()
        if modal is not None:
            from .window_presenter import bring_forward
            bring_forward(modal)
            return
        if self._panel.isVisible():
            self._panel.close_panel()
        else:
            self._panel.open_at(x, y)

    def open_at(self, x: int, y: int) -> None:
        self.request_open.emit(int(x), int(y))

    @Slot(int, int)
    def _on_open(self, x: int, y: int) -> None:
        modal = QApplication.activeModalWidget()
        if modal is not None:
            from .window_presenter import bring_forward
            bring_forward(modal)
            return
        self._panel.open_at(x, y)


class OutsideClickFilter(QObject):
    """全局鼠标事件过滤器：点击面板外部时关闭（已钉住时不自动关闭）。"""

    def __init__(self, panel: ActionPanel) -> None:
        super().__init__()
        self._panel = panel

    def eventFilter(self, obj, ev) -> bool:
        if ev.type() == QEvent.MouseButtonPress and self._panel.isVisible() and not self._panel._pinned:
            gp = ev.globalPosition().toPoint()
            if not self._panel.frameGeometry().contains(gp):
                self._panel.close_panel()
        return False
