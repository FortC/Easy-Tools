"""配置中心（现代侧边栏 + 卡片式设置 + 保存即生效）。

硬要求：**保存即生效**。每次点保存都直接走 ConfigStore.update()，
由它广播变更，钩子/面板/规则/主题即时重载，无需重启。
"""

from __future__ import annotations

import json
import webbrowser
from typing import Any, Dict, List

from PySide6.QtCore import QSize, Qt, Signal, Slot
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog,
                               QDoubleSpinBox, QFileDialog, QFormLayout, QFrame,
                               QGroupBox, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMessageBox,
                               QPlainTextEdit, QPushButton, QScrollArea,
                               QSpinBox, QStackedWidget, QTabWidget,
                               QTextBrowser, QVBoxLayout, QWidget)

from .. import __version__
from ..core.actions.processors import all_processors
from ..core.log import get_logger
from ..core.paths import config_path, data_dir, log_path
from . import icons, labels, theme
from .background import submit
from .chain_editor import ChainEditorDialog
from .widgets import Column, Field, JsonTableEditor

log = get_logger("settings")

AUTHOR_NAME = "Caoyuhao"
AUTHOR_EMAIL = "1245507952@qq.com"
HOMEPAGE_URL = "https://www.clblog.online"
GITHUB_URL = "https://github.com/FortC/Easy-Tools"
GITEE_URL = "https://gitee.com/caoyuhao97/Easy-Tools"
ISSUES_URL = "https://github.com/FortC/Easy-Tools/issues"


def _make(f: Field, value: Any):
    """按字段类型造控件，返回 (控件, 取值闭包, 赋值闭包)。"""
    if f.type == "bool":
        w = QCheckBox()
        w.setChecked(bool(value))
        return w, (lambda: w.isChecked()), (lambda v: w.setChecked(bool(v)))
    if f.type == "int":
        w = QSpinBox()
        w.setRange(-1000000, 1000000)
        w.setValue(int(value or 0))
        return w, (lambda: int(w.value())), (lambda v: w.setValue(int(v)))
    if f.type == "float":
        w = QDoubleSpinBox()
        w.setRange(0.0, 100.0)
        w.setDecimals(2)
        w.setSingleStep(0.02)
        w.setValue(float(value or 0))
        return w, (lambda: round(float(w.value()), 3)), (lambda v: w.setValue(float(v)))
    if f.type == "enum":
        w = QComboBox()
        for opt in f.options:
            w.addItem(f.labels.get(opt, opt), opt)
        w.setCurrentIndex(max(0, w.findData(value)))
        return w, (lambda: w.currentData()), (lambda v: w.setCurrentIndex(max(0, w.findData(v))))
    if f.type == "group_order":
        from PySide6.QtWidgets import QAbstractItemView
        host = QWidget()
        lay = QVBoxLayout(host)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        listing = QListWidget()
        listing.setDragDropMode(QAbstractItemView.InternalMove)
        host.setMaximumHeight(390)
        lay.setAlignment(Qt.AlignTop)
        listing.setFixedHeight(310)
        lay.addWidget(listing)

        def setter(values):
            listing.clear()
            listing.addItems(list(dict.fromkeys(values or [])))
            if listing.count():
                listing.setCurrentRow(0)

        def move(delta):
            row = listing.currentRow()
            if row >= 0 and 0 <= row + delta < listing.count():
                item = listing.takeItem(row)
                listing.insertItem(row + delta, item)
                listing.setCurrentRow(row + delta)

        buttons = QHBoxLayout()
        for title, delta in (("上移", -1), ("下移", 1)):
            button = QPushButton(title)
            button.clicked.connect(lambda checked=False, d=delta: move(d))
            buttons.addWidget(button)
        buttons.addStretch()
        lay.addLayout(buttons)
        setter(value)
        return host, (lambda: [listing.item(i).text() for i in range(listing.count())]), setter
    if f.type == "list":
        w = QPlainTextEdit()
        w.setPlainText("\n".join(str(x) for x in (value or [])))
        w.setMaximumHeight(110)
        return (
            w,
            (lambda: [ln.strip() for ln in w.toPlainText().splitlines() if ln.strip()]),
            (lambda v: w.setPlainText("\n".join(str(x) for x in (v or [])))),
        )
    if f.type == "textarea":
        w = QPlainTextEdit()
        w.setPlainText(str(value or ""))
        w.setMinimumHeight(80)
        return w, (lambda: w.toPlainText()), (lambda v: w.setPlainText(str(v)))
    w = QLineEdit()
    w.setText(str(value if value is not None else ""))
    return w, (lambda: w.text()), (lambda v: w.setText(str(v)))


class FormPage(QWidget):
    """卡片化设置表单页（内置滚动支持，适应各种窗口尺寸）。"""

    def __init__(self, fields: List[Field], data: Dict[str, Any], parent=None,
                 title: str = "", subtitle: str = "", margins: tuple[int, int, int, int] = (22, 18, 22, 22)) -> None:
        super().__init__(parent)
        self._data = dict(data)
        self._getters = []

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        inner = QWidget(scroll)
        inner_lay = QVBoxLayout(inner)
        inner_lay.setContentsMargins(*margins)
        inner_lay.setSpacing(12)

        card = QFrame(inner)
        card.setObjectName("Card")
        card_lay = QVBoxLayout(card)
        card_lay.setContentsMargins(20, 18, 20, 18)
        card_lay.setSpacing(10)

        if title:
            t = QLabel(title, card)
            t.setObjectName("SectionTitle")
            card_lay.addWidget(t)
        if subtitle:
            s = QLabel(subtitle, card)
            s.setObjectName("HintLabel")
            s.setWordWrap(True)
            card_lay.addWidget(s)

        form = QFormLayout()
        form.setHorizontalSpacing(18)
        form.setVerticalSpacing(11)
        for f in fields:
            w, get, setter = _make(f, self._data.get(f.key, f.default))
            form.addRow(f.label, w)
            if f.hint:
                hint = QLabel(f.hint, card)
                hint.setObjectName("HintLabel")
                hint.setWordWrap(True)
                form.addRow("", hint)
            self._getters.append((f.key, get, setter))
        card_lay.addLayout(form)
        inner_lay.addWidget(card)
        inner_lay.addStretch(1)
        scroll.setWidget(inner)
        outer.addWidget(scroll)

    def collect(self) -> Dict[str, Any]:
        out = dict(self._data)
        for key, get, _s in self._getters:
            out[key] = get()
        return out


class SidebarTabs(QWidget):
    """左侧现代导航 + 顶部标题栏 + 内容堆栈，保持现有调用契约。"""

    currentChanged = Signal(int)

    _MARKS = {
        "软件更新": "rocket", "动作库": "layout-grid", "综合配置": "settings",
        "文本片段": "text", "特定操作区规则": "crosshair", "事件链": "workflow",
        "触发设置": "mouse-pointer-click", "面板样式": "palette",
        "分类排序": "list-ordered", "OCR 设置": "scan-text", "文本输入": "keyboard",
        "隐私保护": "shield-check", "知识库": "database", "本机模型": "cpu",
        "数据/导入导出": "arrow-down-up", "办公工具": "file-spreadsheet",
        "定时提醒": "clock", "运行任务": "list-ordered",
        "剪贴板历史": "clipboard-list", "关于与联系": "info",
    }
    _SUBTITLES = {
        "动作库": "管理动作面板按钮、分类与快捷参数，支持一步新增文本按钮",
        "办公工具": "Word / Excel / 开发者本机处理器：粘贴对比预览，不修改原文档",
        "事件链": "编排多步骤自动化工作流（条件、循环、Office 宏与受控 Python 节点）",
        "文本片段": "管理高频常用语模板，支持 {date} {time} {clipboard} {ocr_text} 变量",
        "知识库": "导入本机 Excel 题库与 Word 文档，供截图 OCR 与 AI 离线检索问答",
        "定时提醒": "本机定时与重复提醒，弹窗严格继承隐私防捕获模式",
        "运行任务": "实时观测后台任务与工作流每步耗时，支持一键中断",
        "综合配置": "隐私保护、灰度更新、触发方式、深浅主题、剪贴板历史与模型配置",
    }
    _CONFIG_PAGES = {
        "隐私保护", "软件更新", "触发设置", "面板样式", "剪贴板历史",
        "特定操作区规则", "分类排序", "性能与运行", "OCR 设置",
        "本机模型", "文本输入", "数据/导入导出", "关于与联系",
    }
    _PRIMARY = ["动作库", "办公工具", "事件链", "文本片段", "知识库", "定时提醒", "运行任务", "综合配置"]

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._titles: List[str] = []
        self._pages = QStackedWidget(self)
        self._pages.setObjectName("SettingsPages")
        self._config_tabs = QTabWidget(self)
        self._config_tabs.setObjectName("ComprehensiveConfigurationTabs")
        self._config_tabs.setUsesScrollButtons(True)
        self._page_indexes: Dict[int, int] = {}
        self._config_indexes: Dict[int, int] = {}
        self._comprehensive_index: int | None = None

        self._nav = QListWidget(self)
        self._nav.setObjectName("SettingsNavigation")
        self._nav.setFixedWidth(204)
        self._nav.setIconSize(QSize(18, 18))
        self._nav.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        sidebar = QFrame(self)
        sidebar.setObjectName("SettingsSidebar")
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(10, 16, 10, 14)
        side.setSpacing(6)

        brand_row = QHBoxLayout()
        brand_row.setContentsMargins(6, 0, 6, 0)
        brand_row.setSpacing(8)
        self._logo = QLabel(sidebar)
        self._logo.setFixedSize(28, 28)
        self._logo.setAlignment(Qt.AlignCenter)
        brand_row.addWidget(self._logo)
        brand = QLabel("Easy-Tools", sidebar)
        brand.setObjectName("SettingsBrand")
        brand_row.addWidget(brand, 1)
        side.addLayout(brand_row)

        sub = QLabel(f"v{__version__} · 隐私效率工作台", sidebar)
        sub.setObjectName("SettingsBrandSub")
        side.addWidget(sub)

        side.addWidget(self._nav, 1)

        self.privacy_status = QLabel("隐私模式 · 已开启", sidebar)
        self.privacy_status.setObjectName("PrivacyStatus")
        self.privacy_status.setWordWrap(True)
        self.privacy_status.setCursor(Qt.PointingHandCursor)
        self.privacy_status.setToolTip("点击前往「隐私保护」查看各窗口防捕获状态")
        side.addWidget(self.privacy_status)

        content = QWidget(self)
        content_lay = QVBoxLayout(content)
        content_lay.setContentsMargins(0, 0, 0, 0)
        content_lay.setSpacing(0)

        page_head = QFrame(content)
        page_head.setObjectName("SettingsPageHeader")
        head_lay = QVBoxLayout(page_head)
        head_lay.setContentsMargins(24, 14, 24, 12)
        head_lay.setSpacing(2)
        self._page_title = QLabel("", page_head)
        self._page_title.setObjectName("SettingsPageTitle")
        head_lay.addWidget(self._page_title)
        self._page_subtitle = QLabel("", page_head)
        self._page_subtitle.setObjectName("SettingsPageSubtitle")
        head_lay.addWidget(self._page_subtitle)
        content_lay.addWidget(page_head)
        content_lay.addWidget(self._pages, 1)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(sidebar)
        layout.addWidget(content, 1)
        self._nav.currentRowChanged.connect(self._select_page)
        self.refresh_icons("light")

    def refresh_icons(self, theme_name: str = "light") -> None:
        p = theme.palette(theme_name)
        pm = icons.pixmap("zap", 16, "#ffffff")
        if pm is not None:
            self._logo.setPixmap(pm)
        self._logo.setStyleSheet(f"background:{p['accent']};border-radius:8px;")
        for row in range(self._nav.count()):
            item = self._nav.item(row)
            logical = item.data(Qt.UserRole)
            if 0 <= logical < len(self._titles):
                mark = self._MARKS.get(self._titles[logical])
                if mark and icons.has_icon(mark):
                    item.setIcon(icons.icon(mark, p["text_dim"], 18))

    def addTab(self, page: QWidget, title: str) -> int:
        logical_index = len(self._titles)
        self._titles.append(title)
        if title in self._CONFIG_PAGES:
            self._config_indexes[logical_index] = self._config_tabs.addTab(page, title)
            return logical_index
        self._page_indexes[logical_index] = self._pages.addWidget(page)
        self._add_nav_item(logical_index, title)
        if len(self._page_indexes) == 1:
            self._nav.setCurrentRow(0)
        return logical_index

    def _add_nav_item(self, logical_index: int, title: str) -> None:
        display = {"事件链": "工作流", "动作库": "工具管理", "特定操作区规则": "软件适用规则"}.get(title, title)
        item = QListWidgetItem(display)
        item.setData(Qt.UserRole, logical_index)
        item.setToolTip(title)
        mark = self._MARKS.get(title)
        if mark and icons.has_icon(mark):
            item.setIcon(icons.icon(mark, "#64748b", 18))
        self._nav.addItem(item)

    def _select_page(self, index: int) -> None:
        if index < 0:
            return
        item = self._nav.item(index)
        logical_index = item.data(Qt.UserRole)
        self._pages.setCurrentIndex(self._page_indexes[logical_index])
        self._page_title.setText(item.text())
        raw_title = self._titles[logical_index] if 0 <= logical_index < len(self._titles) else ""
        self._page_subtitle.setText(self._SUBTITLES.get(raw_title, ""))
        self.currentChanged.emit(logical_index)

    def currentWidget(self) -> QWidget | None:
        if (self._comprehensive_index is not None and
                self._pages.currentIndex() == self._page_indexes[self._comprehensive_index]):
            return self._config_tabs.currentWidget()
        return self._pages.currentWidget()

    def count(self) -> int:
        return len(self._titles)

    def tabText(self, index: int) -> str:
        return self._titles[index]

    def index_of(self, title: str) -> int:
        for i, t in enumerate(self._titles):
            if t == title:
                return i
        return -1

    def select_by_title(self, title: str) -> bool:
        idx = self.index_of(title)
        if idx >= 0:
            self.setCurrentIndex(idx)
            return True
        return False

    def setCurrentIndex(self, index: int) -> None:
        target = index
        if index in self._config_indexes and self._comprehensive_index is not None:
            self._config_tabs.setCurrentIndex(self._config_indexes[index])
            target = self._comprehensive_index
        for row in range(self._nav.count()):
            item = self._nav.item(row)
            if item.data(Qt.UserRole) == target:
                self._nav.setCurrentRow(row)
                return

    def arrange_navigation(self):
        if self._comprehensive_index is None:
            self._comprehensive_index = len(self._titles)
            self._titles.append("综合配置")
            self._page_indexes[self._comprehensive_index] = self._pages.addWidget(self._config_tabs)
            self._add_nav_item(self._comprehensive_index, "综合配置")
        self._nav.blockSignals(True)
        items = [self._nav.takeItem(0) for _ in range(self._nav.count())]
        items.sort(key=lambda item: self._PRIMARY.index(self._titles[item.data(Qt.UserRole)])
                   if self._titles[item.data(Qt.UserRole)] in self._PRIMARY else 100 + item.data(Qt.UserRole))
        for item in items:
            self._nav.addItem(item)
        self._nav.blockSignals(False)
        self.setCurrentIndex(next(i for i, title in enumerate(self._titles) if title == "动作库"))


class _ChainBox(QGroupBox):
    """事件链列表里的可选中卡片：单击选中高亮，双击进入编辑。"""

    clicked = Signal()
    double_clicked = Signal()

    def __init__(self, chain: Dict[str, Any], parent=None) -> None:
        super().__init__("%s（%s）" % (chain.get("name", "?"), chain.get("id", "?")), parent)
        self._et_chain = chain
        self._et_selected = False
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("单击选中；双击直接编辑")
        self.set_selected(False)

    def set_selected(self, on: bool) -> None:
        self._et_selected = bool(on)
        self.setStyleSheet(
            "QGroupBox { border: 1.5px solid #2563eb; border-radius: 12px; margin-top: 12px; }"
            if on else
            "QGroupBox { border-radius: 12px; margin-top: 12px; }"
        )

    def mousePressEvent(self, ev) -> None:
        if ev.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(ev)

    def mouseDoubleClickEvent(self, ev) -> None:
        if ev.button() == Qt.LeftButton:
            self.double_clicked.emit()
        super().mouseDoubleClickEvent(ev)


class SettingsWindow(QWidget):
    """配置中心主窗口。"""

    def __init__(self, service, parent=None) -> None:
        super().__init__(parent)
        self.service = service
        self.store = service.store
        self.setWindowTitle(f"Easy-Tools v{__version__} 配置中心")
        self.resize(1120, 740)
        self.setMinimumSize(940, 600)
        theme_name = self.store.section("panel", {}).get("theme", "light")
        self.setStyleSheet(theme.settings_qss(theme_name))

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.tabs = SidebarTabs(self)
        self.tabs.privacy_status.mousePressEvent = lambda _ev: self.tabs.select_by_title("隐私保护")
        root.addWidget(self.tabs, 1)

        footer = QFrame(self)
        footer.setObjectName("SettingsFooter")
        footer_lay = QHBoxLayout(footer)
        footer_lay.setContentsMargins(20, 10, 20, 10)
        footer_lay.setSpacing(10)
        self.status = QLabel("", footer)
        self.status.setObjectName("SettingsStatus")
        self.status.setWordWrap(True)
        footer_lay.addWidget(self.status, 1)

        reload_btn = self.reload_btn = QPushButton("放弃修改", footer)
        reload_btn.setObjectName("QuietButton")
        reload_btn.clicked.connect(self.reload_from_store)
        footer_lay.addWidget(reload_btn)
        self.save_btn = QPushButton("保存并立即生效", footer)
        self.save_btn.setObjectName("PrimaryButton")
        self.save_btn.clicked.connect(self.save)
        footer_lay.addWidget(self.save_btn)
        root.addWidget(footer)

        self._build_tabs()
        self.reload_from_store()

    # ------------------------------------------------------------ 选项数据与可视化编辑
    def _action_choices(self) -> Dict[str, List[str]]:
        return {}

    @staticmethod
    def _parse_params(raw) -> dict:
        if isinstance(raw, dict):
            return dict(raw)
        if isinstance(raw, str) and raw.strip():
            try:
                val = json.loads(raw)
                return dict(val) if isinstance(val, dict) else {}
            except (TypeError, ValueError):
                return {}
        return {}

    def _prepare_action_edit(self, row: Dict[str, Any]):
        """为常用动作提供友好的中文表单字段，告别手写 JSON。"""
        kind = str(row.get("kind") or "")
        params = self._parse_params(row.get("params"))
        base_fields = [f for f in self.action_editor.fields if f.key not in ("params", "kind")]

        if kind in ("text.input", "snippet.input"):
            fields = base_fields + [
                Field("mode", "输入方式", "enum", ["", "paste", "type"],
                      labels={"": "跟随全局设置", "paste": "粘贴", "type": "逐字手打"}),
                Field("text_content", "文本内容", "textarea",
                      hint="此处显示完整文本，换行和变量会原样保留。"),
                Field("other_params", "其他参数（JSON）", "textarea",
                      hint="高级参数；通常留空即可。"),
            ]
            prepared = dict(row)
            prepared["mode"] = str(params.get("mode") or "")
            if kind == "text.input":
                prepared["text_content"] = str(params.get("text") or "")
                extras = {k: v for k, v in params.items() if k not in ("text", "mode")}
            else:
                sid = str(params.get("snippet_id") or "")
                prepared["_linked_snippet_id"] = sid
                prepared["text_content"] = next(
                    (str(s.get("text") or "") for s in self.snippet_editor._rows
                     if str(s.get("id")) == sid), "")
                extras = {k: v for k, v in params.items() if k not in ("snippet_id", "mode")}
            prepared["other_params"] = json.dumps(extras, ensure_ascii=False, indent=2)
            return fields, prepared

        if kind == "open.url":
            fields = base_fields + [Field("_p_url", "目标网址", "text", hint="如 https://www.bing.com")]
            prepared = dict(row, _p_url=str(params.get("url") or ""))
            return fields, prepared

        if kind in ("open.app", "open.file", "open.explorer_select"):
            fields = base_fields + [
                Field("_p_target", "程序名或文件路径", "text", hint="支持环境变量如 %USERPROFILE%"),
                Field("_p_args", "启动参数（可选）", "text"),
            ]
            prepared = dict(row, _p_target=str(params.get("target") or params.get("path") or ""),
                            _p_args=str(params.get("args") or ""))
            return fields, prepared

        if kind == "system.send_hotkey":
            fields = base_fields + [
                Field("_p_combo", "快捷键组合", "text", hint="如 ctrl+shift+t、win+d、alt+f4"),
            ]
            return fields, dict(row, _p_combo=str(params.get("combo") or ""))

        if kind == "system.window_snap":
            fields = base_fields + [
                Field("_p_mode", "分屏模式", "enum",
                      ["left", "right", "top", "bottom", "center", "maximize"],
                      labels={"left": "左半屏", "right": "右半屏", "top": "上半屏",
                              "bottom": "下半屏", "center": "屏幕居中", "maximize": "最大化"}),
            ]
            return fields, dict(row, _p_mode=str(params.get("mode") or "left"))

        if kind == "system.media_control":
            fields = base_fields + [
                Field("_p_command", "媒体指令", "enum",
                      ["play_pause", "next", "prev", "mute", "vol_up", "vol_down"],
                      labels={"play_pause": "播放/暂停", "next": "下一曲", "prev": "上一曲",
                              "mute": "静音切换", "vol_up": "音量加", "vol_down": "音量减"}),
            ]
            return fields, dict(row, _p_command=str(params.get("command") or "play_pause"))

        if kind == "system.open_search":
            fields = base_fields + [
                Field("_p_template", "搜索网址模板", "text",
                      hint="使用 {query} 作为选中词占位符，如 https://www.bing.com/search?q={query}"),
            ]
            return fields, dict(row, _p_template=str(params.get("template") or "https://www.bing.com/search?q={query}"))

        if kind == "clipboard.processor":
            procs = all_processors()
            proc_ids = sorted(procs.keys())
            fields = base_fields + [
                Field("_p_processor", "文本处理器", "enum", proc_ids,
                      labels={pid: f"{procs[pid].name} ({pid})" for pid in proc_ids}),
                Field("_p_auto_paste", "处理后自动粘贴回原窗口", "bool", default=True),
            ]
            return fields, dict(
                row,
                _p_processor=str(params.get("processor") or (proc_ids[0] if proc_ids else "")),
                _p_auto_paste=bool(params.get("auto_paste", False)),
            )

        return self.action_editor.fields, row

    def _apply_action_edit(self, original: Dict[str, Any], edited: Dict[str, Any]):
        """把可视化表单字段写回 params 字典。"""
        kind = str(original.get("kind") or "")
        if kind in ("text.input", "snippet.input") and edited.get("kind") == kind:
            try:
                extras = json.loads(str(edited.get("other_params") or "{}"))
            except (TypeError, ValueError):
                extras = None
            if not isinstance(extras, dict):
                edited["params"] = str(edited.get("other_params") or "")
                for k in ("text_content", "other_params", "mode"):
                    edited.pop(k, None)
                return edited
            params = dict(extras)
            params["mode"] = str(edited.get("mode") or "")
            if kind == "text.input":
                params["text"] = str(edited.get("text_content") or "")
            else:
                orig_p = self._parse_params(original.get("params"))
                sid = str(orig_p.get("snippet_id") or "")
                params["snippet_id"] = sid
                for snippet in self.snippet_editor._rows:
                    if str(snippet.get("id")) == sid:
                        snippet["text"] = str(edited.get("text_content") or "")
                        break
                self.snippet_editor._reload()
            edited["params"] = params
            for key in ("_linked_snippet_id", "text_content", "other_params", "mode"):
                edited.pop(key, None)
            return edited

        if "_p_url" in edited:
            edited["params"] = {"url": str(edited.pop("_p_url") or "").strip()}
        elif "_p_target" in edited:
            p = {"target": str(edited.pop("_p_target") or "").strip()}
            args = str(edited.pop("_p_args", "") or "").strip()
            if args:
                p["args"] = args
            edited["params"] = p
        elif "_p_combo" in edited:
            edited["params"] = {"combo": str(edited.pop("_p_combo") or "").strip().lower()}
        elif "_p_mode" in edited:
            edited["params"] = {"mode": str(edited.pop("_p_mode") or "left")}
        elif "_p_command" in edited:
            edited["params"] = {"command": str(edited.pop("_p_command") or "play_pause")}
        elif "_p_template" in edited:
            edited["params"] = {"template": str(edited.pop("_p_template") or "").strip()}
        elif "_p_processor" in edited:
            edited["params"] = {
                "processor": str(edited.pop("_p_processor") or ""),
                "auto_paste": bool(edited.pop("_p_auto_paste", False)),
            }
        else:
            for k in ("text_content", "mode", "other_params"):
                edited.pop(k, None)
        return edited

    def _rule_choices(self) -> Dict[str, List[str]]:
        names = ["%s（%s）" % (a.get("name"), a.get("id"))
                 for a in self.store.section("actions", [])]
        return {"action_ids": names}

    # ------------------------------------------------------------ 页面构建
    def _build_tabs(self) -> None:
        cfg = self.store.get()
        from .office_tools_page import OfficeToolsPage
        from .reminders_page import RemindersPage
        from .tasks_page import TasksPage
        from .update_page import SoftwareUpdatePage

        self.office_tools_page = OfficeToolsPage(self.service, self)
        self.tabs.addTab(self.office_tools_page, "办公工具")
        self.reminders_page = RemindersPage(self.store, self)
        self.tasks_page = TasksPage(self.service.tasks, self)

        # ---- 综合配置子页顺序：隐私保护与灰度更新置前
        self._build_privacy_tab(cfg)
        self.update_page = SoftwareUpdatePage(self)
        self.tabs.addTab(self.update_page, "软件更新")

        self.action_editor = JsonTableEditor(
            [Column("name", "名称", 130), Column("group", "分组", 100),
             Column("kind", "类型", 108, fmt=lambda r: labels.kind_label(r.get("kind"))),
             Column("zone", "操作区", 82, fmt=lambda r: labels.zone_label(r.get("zone"))),
             Column("icon", "图标", 110),
             Column("params", "参数", 260, fmt=lambda r: labels.describe_params(r, self.store))],
            [Field("name", "名称"),
             Field("group", "分组", default="效率工具"),
             Field("icon", "图标", "icon", default="star"),
             Field("zone", "操作区", "enum", ["public", "context"],
                   "公共区=始终显示；特定操作区=仅被规则命中时显示",
                   labels={"public": "公共区", "context": "特定操作区"}),
             Field("kind", "类型", "enum", labels.kind_choices(),
                   "决定执行逻辑；常用类型支持双击直接中文表单编辑",
                   labels={k: labels.kind_label(k) for k in labels.kind_choices()}),
             Field("order", "排序", "int", default=100),
             Field("params", "参数", "textarea",
                   hint='高级参数 JSON，如 {"text":"你好","mode":"type"}；常用类型保存后双击即可进入中文表单')],
            "act", choices_fn=self._action_choices, title="动作")
        self.action_editor.prepare_edit = self._prepare_action_edit
        self.action_editor.apply_edit = self._apply_action_edit

        tab = QWidget()
        lay = QVBoxLayout(tab)
        lay.setContentsMargins(22, 16, 22, 16)
        lay.setSpacing(10)

        top_card = QFrame(tab)
        top_card.setObjectName("Card")
        top_lay = QHBoxLayout(top_card)
        top_lay.setContentsMargins(14, 10, 14, 10)
        top_lay.setSpacing(10)
        top_lay.addWidget(QLabel("分类筛选："))
        self._group_filter = QComboBox()
        self._group_filter.setMinimumWidth(150)
        top_lay.addWidget(self._group_filter)
        self._group_filter.currentTextChanged.connect(self._apply_group_filter)

        qbtn = QPushButton("＋ 新增文本按钮（一步完成）")
        qbtn.setObjectName("PrimaryButton")
        qbtn.clicked.connect(self.quick_add_text_button)
        top_lay.addWidget(qbtn)

        qtip = QLabel("在动作面板中右键任意卡片可快速置顶到「常用置顶」")
        qtip.setObjectName("HintLabel")
        qtip.setWordWrap(True)
        top_lay.addWidget(qtip, 1)
        lay.addWidget(top_card)

        lay.addWidget(self.action_editor, 1)
        self.tabs.addTab(tab, "动作库")
        self.tabs.currentChanged.connect(
            lambda _i: self._rebuild_group_filter()
            if self.tabs.currentWidget() is tab else None)
        self.action_editor.rows_changed.connect(self._rebuild_group_filter)
        self._rebuild_group_filter()

        self.snippet_editor = JsonTableEditor(
            [Column("name", "名称", 140), Column("group", "分组", 110),
             Column("text", "内容", 340)],
            [Field("name", "名称"),
             Field("group", "分组", default="常用语"),
             Field("order", "排序", "int", default=100),
             Field("text", "内容", "textarea",
                   hint="支持变量 {date} {time} {datetime} {clipboard} {ocr_text}")],
            "snip", title="片段")
        snip_wrap = QWidget()
        snip_lay = QVBoxLayout(snip_wrap)
        snip_lay.setContentsMargins(22, 16, 22, 16)
        snip_lay.addWidget(self.snippet_editor, 1)
        self.tabs.addTab(snip_wrap, "文本片段")

        self.rule_editor = JsonTableEditor(
            [Column("name", "规则名", 130), Column("processes", "进程名", 180),
             Column("title_regex", "标题正则", 140), Column("ocr_keywords", "OCR 关键词", 130),
             Column("action_ids", "动作", 220)],
            [Field("name", "规则名"),
             Field("match", "匹配方式", "enum", ["any", "all"],
                   "any=填写的条件任意命中即可；all=全部命中"),
             Field("order", "排序", "int", default=100),
             Field("processes", "进程名（每行一个，* 通配）", "list",
                   hint="如 winword.exe / code.exe / chrome.exe；留空表示不限"),
             Field("title_regex", "窗口标题正则（每行一个）", "list"),
             Field("ocr_keywords", "OCR 关键词（每行一个）", "list",
                   hint="需要 OCR 后端可用，否则永不命中"),
             Field("action_ids", "命中后显示的动作", "multi")],
            "rule", choices_fn=self._rule_choices, title="规则")
        rule_wrap = QWidget()
        rule_lay = QVBoxLayout(rule_wrap)
        rule_lay.setContentsMargins(22, 16, 22, 16)
        rule_lay.addWidget(self.rule_editor, 1)
        self.tabs.addTab(rule_wrap, "特定操作区规则")

        self._build_chain_tab(cfg)
        self._build_simple_tabs(cfg)
        self.tabs.addTab(self.reminders_page, "定时提醒")
        self.tabs.addTab(self.tasks_page, "运行任务")
        self.performance_page = FormPage([
            Field("reduce_effects", "减少阴影和视觉特效（推荐低配机器开启）", "bool", default=True),
            Field("model_idle_minutes", "离线模型空闲后释放（分钟，1～120）", "int", default=5),
        ], cfg.get("performance", {}), title="性能与资源控制",
            subtitle="控制视觉特效与本机离线大模型的自动内存回收时机。")
        self.tabs.addTab(self.performance_page, "性能与运行")
        self._build_about_tab()
        self.tabs.arrange_navigation()

    # ------------------------------------------------------------ 隐私保护专页
    def _build_privacy_tab(self, cfg: Dict[str, Any]) -> None:
        container = QWidget()
        lay = QVBoxLayout(container)
        lay.setContentsMargins(22, 16, 22, 16)
        lay.setSpacing(12)

        banner = QFrame(container)
        banner.setObjectName("PrivacyCard")
        blay = QVBoxLayout(banner)
        blay.setContentsMargins(18, 14, 18, 14)
        blay.setSpacing(6)
        btitle = QLabel("隐私防捕获 · 最高优先级核心保障", banner)
        btitle.setObjectName("SectionTitle")
        blay.addWidget(btitle)
        self._privacy_diag = QLabel("", banner)
        self._privacy_diag.setWordWrap(True)
        blay.addWidget(self._privacy_diag)
        btn_row = QHBoxLayout()
        recheck = QPushButton("立即复检所有窗口防捕获状态", banner)
        recheck.clicked.connect(self._refresh_privacy_diag)
        btn_row.addWidget(recheck)
        btn_row.addStretch(1)
        blay.addLayout(btn_row)
        lay.addWidget(banner)

        self.privacy_page = FormPage([
            Field("exclude_from_capture", "截图/录屏时隐藏 Easy-Tools 全部窗口", "bool",
                  hint="开启后，动作面板、配置中心、剪贴板历史、屏幕贴图、取色器及所有弹窗均通过 "
                  "Windows DWM SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE) 请求从截图/录屏捕获中排除，"
                  "并自动屏蔽系统托盘气泡通知。内部截图与 OCR 不会临时撤销此保护。\n"
                  "能力边界：依赖受支持的 Windows/DWM 捕获接口，不保证阻止直接进程内存读取、辅助功能接口（UIA）或物理摄像头拍屏。"),
        ], cfg.get("privacy", {}), title="核心隐私开关", margins=(0, 0, 0, 0))
        lay.addWidget(self.privacy_page, 1)
        self.tabs.addTab(container, "隐私保护")

    def _refresh_privacy_diag(self) -> None:
        app = QApplication.instance()
        enabled = bool(self.store.section("privacy", {}).get("exclude_from_capture", True))
        visible = [w for w in (app.topLevelWidgets() if app else []) if w.isVisible()]
        protected = [w for w in visible if w.property("captureProtectionApplied")]
        if enabled:
            self._privacy_diag.setText(
                f"当前状态：已启用防捕获保护 ｜ 托盘气泡：已静默屏蔽 ｜ "
                f"当前可见顶层窗口 {len(visible)} 个，已确认应用 WDA_EXCLUDEFROMCAPTURE：{len(protected)} 个。"
            )
        else:
            self._privacy_diag.setText(
                "当前状态：窗口捕获隐私保护已关闭（建议重新勾选下方开关并保存，立即对全部顶层窗口生效）。"
            )

    # ------------------------------------------------------------ 自助：文本按钮
    def _rebuild_group_filter(self) -> None:
        groups = sorted({str(a.get("group") or "未分组")
                         for a in self.action_editor.rows()})
        cur = self._group_filter.currentText()
        if cur and cur != "全部分类" and cur not in groups:
            groups.append(cur)
        self._group_filter.blockSignals(True)
        self._group_filter.clear()
        self._group_filter.addItem("全部分类")
        for g in groups:
            self._group_filter.addItem(g)
        if cur:
            self._group_filter.setCurrentText(cur)
        self._group_filter.blockSignals(False)
        self._apply_group_filter()

    def _apply_group_filter(self, *_a) -> None:
        sel = self._group_filter.currentText()
        self.action_editor.new_item_defaults = {"group": sel} if sel and sel != "全部分类" else {}
        for i in range(self.action_editor.table.rowCount()):
            item = self.action_editor.table.item(i, 1)
            text = (item.text() if item else "") or "未分组"
            self.action_editor.table.setRowHidden(i, sel != "全部分类" and text != sel)
        self.action_editor._select_visible(self.action_editor.table.currentRow())

    def quick_add_text_button(self) -> None:
        from .text_button_wizard import TextButtonDialog, quick_add_text_button
        dlg = TextButtonDialog(self)
        if dlg.exec() != TextButtonDialog.Accepted:
            return
        cfg = self.store.get()
        try:
            _snippet, action = quick_add_text_button(cfg, **dlg.values())
        except ValueError as e:
            QMessageBox.warning(self, "无法新增", str(e))
            return
        errs = self.store.update(cfg)
        if errs:
            QMessageBox.warning(self, "新增未生效", "\n".join(errs))
            return
        self.reload_from_store()
        self.status.setText("已新增文本按钮「%s」，面板下次呼出即可见 ｜ %s"
                            % (action["name"], self.service.status_text()))

    # ------------------------------------------------------------ 工作流页
    def _build_chain_tab(self, cfg: Dict[str, Any]) -> None:
        tab = QWidget()
        lay = QVBoxLayout(tab)
        lay.setContentsMargins(22, 16, 22, 16)
        lay.setSpacing(10)
        from ..core.workflow_templates import TEMPLATES
        tpl_card = QFrame(tab)
        tpl_card.setObjectName("Card")
        template_bar = QHBoxLayout(tpl_card)
        template_bar.setContentsMargins(14, 10, 14, 10)
        self.template_choice = QComboBox()
        for index, template in enumerate(TEMPLATES):
            self.template_choice.addItem(template["name"], index)
        template_bar.addWidget(self.template_choice, 1)
        create_template = QPushButton("从模板创建工作流")
        create_template.setObjectName("PrimaryButton")
        create_template.clicked.connect(self.add_template)
        template_bar.addWidget(create_template)
        lay.addWidget(tpl_card)

        self.chain_list = QVBoxLayout()
        holder = QWidget()
        holder.setLayout(self.chain_list)
        scroll = QWidget()
        sl = QVBoxLayout(scroll)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.addWidget(holder)
        sl.addStretch(1)

        area = QScrollArea(tab)
        area.setFrameShape(QFrame.NoFrame)
        area.setWidgetResizable(True)
        area.setWidget(scroll)
        lay.addWidget(area, 1)

        bar = QHBoxLayout()
        for text, slot in (("新增事件链", self.add_chain),
                           ("编辑选中", self.edit_chain),
                           ("删除选中", self.del_chain),
                           ("立即运行选中", self.run_chain)):
            b = QPushButton(text, tab)
            b.clicked.connect(slot)
            bar.addWidget(b)
        bar.addStretch(1)
        lay.addLayout(bar)

        self._chain_rows: List[Dict[str, Any]] = [dict(c) for c in cfg.get("chains", [])]
        self._rebuild_chain_list()
        self.tabs.addTab(tab, "事件链")

    def _rebuild_chain_list(self) -> None:
        while self.chain_list.count():
            it = self.chain_list.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        for c in self._chain_rows:
            box = _ChainBox(c, self)
            b = QVBoxLayout(box)
            steps = c.get("steps") or []
            from .chain_editor import describe_step
            text = "\n".join("  %d. %s" % (i + 1, describe_step(s))
                             for i, s in enumerate(steps)) or "（空）"
            lab = QLabel(text)
            lab.setObjectName("HintLabel")
            lab.setStyleSheet("font-family: Consolas, 'Microsoft YaHei UI', monospace;")
            b.addWidget(QLabel(str(c.get("description", ""))))
            b.addWidget(lab)
            box.setProperty("chain_id", c.get("id"))
            box.clicked.connect(lambda checked=False, b=box: self._select_chain_box(b))

            def _open_editor(b=box):
                self._select_chain_box(b)
                self.edit_chain()

            box.double_clicked.connect(_open_editor)
            self.chain_list.addWidget(box)

    def _select_chain_box(self, box: _ChainBox) -> None:
        for i in range(self.chain_list.count()):
            w = self.chain_list.itemAt(i).widget()
            if isinstance(w, _ChainBox):
                w.set_selected(w is box)

    def _selected_chain(self):
        for i in range(self.chain_list.count()):
            w = self.chain_list.itemAt(i).widget()
            if getattr(w, "_et_selected", False):
                return getattr(w, "_et_chain", None)
        return None

    def add_chain(self) -> None:
        import uuid
        chain = {
            "id": "chain.custom." + uuid.uuid4().hex[:12],
            "name": "新事件链", "description": "",
            "trigger": {"type": "manual"},
            "steps": [{"type": "action", "id": "clipboard.copy"},
                      {"type": "action", "id": "text.strip", "input": "{clipboard}"},
                      {"type": "action", "id": "clipboard.set", "input": "{last.output}"}],
        }
        dialog = ChainEditorDialog(chain, self.service, self)
        if dialog.exec() == QDialog.Accepted:
            value = dialog.result_chain()
            self._chain_rows.append(value)
            self._publish_chain_action(value)
            self._rebuild_chain_list()

    def add_template(self):
        from ..core.workflow_templates import instantiate
        chain = instantiate(self.template_choice.currentData())
        dialog = ChainEditorDialog(chain, self.service, self)
        if dialog.exec() == QDialog.Accepted:
            value = dialog.result_chain()
            self._chain_rows.append(value)
            self._publish_chain_action(value)
            self._rebuild_chain_list()
            self.status.setText("工作流和面板按钮已添加到草稿，请保存并立即生效")

    def _publish_chain_action(self, chain):
        rows = self.action_editor.rows()
        for row in rows:
            if row.get("kind") == "chain.run" and (row.get("params") or {}).get("chain_id") == chain["id"]:
                row["name"] = chain["name"]
                self.action_editor.set_rows(rows)
                return
        rows.append(dict(id="run." + chain["id"], name=chain["name"], kind="chain.run",
                         group="事件链", icon="workflow", zone="public", order=100,
                         params=dict(chain_id=chain["id"])))
        self.action_editor.set_rows(rows)

    def edit_chain(self) -> None:
        c = self._selected_chain()
        if not c:
            self.status.setText("请先在列表中点击选中一条事件链")
            return
        dlg = ChainEditorDialog(c, self.service, self)
        if dlg.exec() == QDialog.Accepted:
            new = dlg.result_chain()
            for i, old in enumerate(self._chain_rows):
                if old is c or old.get("id") == c.get("id"):
                    self._chain_rows[i] = new
                    break
            self._publish_chain_action(new)
            self._rebuild_chain_list()

    def del_chain(self) -> None:
        c = self._selected_chain()
        if c:
            self._chain_rows = [x for x in self._chain_rows if x.get("id") != c.get("id")]
            rows = [row for row in self.action_editor.rows() if not (
                row.get("kind") == "chain.run" and (row.get("params") or {}).get("chain_id") == c.get("id"))]
            self.action_editor.set_rows(rows)
            live_ids = {row.get("id") for row in rows}
            rules = self.rule_editor.rows()
            for rule in rules:
                rule["action_ids"] = [aid for aid in rule.get("action_ids", []) if aid in live_ids]
            self.rule_editor.set_rows(rules)
            self._rebuild_chain_list()

    def run_chain(self) -> None:
        c = self._selected_chain()
        if not c:
            self.status.setText("请先选中一条事件链")
            return
        stored = self.service.runner.find_chain(c.get("id", ""))
        if stored != c:
            self.status.setText("当前工作流尚未保存，请先保存；样本预览请打开编辑器")
            return
        task = self.service.run_chain(c.get("id", ""))
        self.status.setText(("已在后台执行：" + c.get("name", "")) if task else "任务已在执行或队列已满")

    # ------------------------------------------------------------ 简单设置页
    @staticmethod
    def _trigger_form_cfg(cfg: Dict[str, Any]) -> Dict[str, Any]:
        trigger = dict(cfg.get("trigger", {}) or {})
        hotkeys = trigger.get("hotkeys") or []
        hk = next((h for h in hotkeys if h.get("id") == "panel"), {})
        clip_hk = next((h for h in hotkeys if h.get("id") == "clipboard_history"), {})
        trigger["hotkey_panel_enabled"] = bool(hk.get("enabled", False))
        trigger["hotkey_panel_combo"] = str(hk.get("combo", "ctrl+alt+q"))
        trigger["hotkey_clip_enabled"] = bool(clip_hk.get("enabled", False))
        trigger["hotkey_clip_combo"] = str(clip_hk.get("combo", "ctrl+shift+v"))
        return trigger

    def _build_simple_tabs(self, cfg: Dict[str, Any]) -> None:
        self.trigger_page = FormPage([
            Field("middle_button_enabled", "启用鼠标触发", "bool",
                  hint="关闭后只能用下方键盘热键呼出面板"),
            Field("mouse_button", "鼠标触发键", "enum", ["middle", "x1", "x2"],
                  "中键=滚轮按下；X1/X2=鼠标侧键（后退/前进键）。未选中的按键保留系统原生行为",
                  labels={"middle": "中键（默认）", "x1": "侧键 X1（后退）", "x2": "侧键 X2（前进）"}),
            Field("middle_click_mode", "触发键消费模式", "enum",
                  ["swallow_tap", "native_passthrough"],
                  "吞掉按键避免误触网页链接或滚动圆标（默认）；或保留原生行为",
                  labels={"swallow_tap": "吞掉按键避免误触（默认）",
                          "native_passthrough": "保留原生按键行为"}),
            Field("tap_max_ms", "短按上限(ms)", "int"),
            Field("drag_threshold_px", "拖动判定阈值(px)", "int"),
            Field("drag_scroll_enabled", "拖动时模拟滚动", "bool",
                  hint="swallow_tap 模式下由本程序用滚轮事件还原拖动滚动手感"),
            Field("scroll_ticks_per_pixel", "滚动换算(每像素 tick)", "float"),
            Field("notify_enabled", "显示右下角通知", "bool",
                  hint="关闭或开启隐私模式时，系统托盘气泡均不会弹出"),
            Field("hotkey_panel_enabled", "启用面板呼出热键", "bool",
                  hint="全局组合键呼出动作面板，与鼠标触发相互独立"),
            Field("hotkey_panel_combo", "面板呼出热键组合", "text",
                  hint="如 ctrl+alt+q、win+f1；保存时自动校验"),
            Field("hotkey_clip_enabled", "启用剪贴板历史热键", "bool",
                  hint="全局快捷键直达隐私受保护的纯内存剪贴板历史弹窗"),
            Field("hotkey_clip_combo", "剪贴板历史热键组合", "text",
                  hint="默认 ctrl+shift+v")],
            self._trigger_form_cfg(cfg),
            title="触发与热键", subtitle="支持中键、侧键 X1/X2 及多组全局热键，与 Quicker 使用习惯一致。")
        self.tabs.addTab(self.trigger_page, "触发设置")

        panel_cfg = dict(cfg.get("panel", {}))
        panel_cfg["group_order"] = self._panel_group_order(cfg)
        self.panel_page = FormPage([
            Field("theme", "界面主题外观", "enum", ["light", "dark", "system"],
                  "可在晨雾浅色、深空暗色或跟随 Windows 系统主题间即时切换",
                  labels={"light": "晨雾浅色（Light）", "dark": "深空暗色（Dark）", "system": "跟随 Windows 系统"}),
            Field("display_mode", "展示模式", "enum", ["tabs", "scroll"],
                  labels={"tabs": "多 Tab 分类（分页 + 滚轮翻页）", "scroll": "全部分组（连续滚动）"}),
            Field("max_rows", "每页最多行数", "int"),
            Field("columns", "网格列数", "int"),
            Field("cell_width", "格子宽", "int"),
            Field("cell_height", "格子高", "int"),
            Field("opacity", "不透明度", "float"),
            Field("show_search", "显示搜索框", "bool"),
            Field("show_groups", "显示分组标题", "bool"),
            Field("show_icon", "显示图标", "bool"),
            Field("cursor_offset", "光标偏移(px)", "int"),
            Field("flip_at_edges", "越界自动翻转", "bool")],
            panel_cfg,
            title="面板外观与布局", subtitle="保存后动作面板与配置中心立即切换主题与尺寸。")
        self.tabs.addTab(self.panel_page, "面板样式")

        self.clipboard_history_page = FormPage([
            Field("enabled", "启用本地内存剪贴板历史", "bool",
                  hint="纯内存驻留（退出即清空，绝不落盘、绝不写日志）；自动跳过密码管理器及带系统隐私标记的内容。"),
            Field("max_items", "最多保留条数（10～500）", "int", default=60),
            Field("ignore_processes", "额外忽略的进程名（每行一个）", "list",
                  hint="内置已自动忽略 KeePass / 1Password / Bitwarden / Enpass / LastPass 等密码管理器。"),
        ], cfg.get("clipboard_history", {}),
            title="隐私优先剪贴板历史", subtitle="所有历史条目仅保存在进程内存中，弹窗完全继承防捕获隐私保护。")
        self.tabs.addTab(self.clipboard_history_page, "剪贴板历史")

        self.group_order_page = FormPage([
            Field("group_order", "大分类顺序", "group_order",
                  hint="拖动或选中后上移/下移；识别到软件规则时，▸ 专属分类与「常用置顶」自动优先显示。")],
            panel_cfg, title="分类 Tab 排序")
        self.tabs.addTab(self.group_order_page, "分类排序")

        ocr_page = QWidget()
        ocr_lay = QVBoxLayout(ocr_page)
        ocr_lay.setContentsMargins(22, 16, 22, 16)
        ocr_lay.setSpacing(10)
        ocr_card = QFrame(ocr_page)
        ocr_card.setObjectName("Card")
        ocard_lay = QVBoxLayout(ocr_card)
        ocard_lay.setContentsMargins(16, 12, 16, 12)
        self.ocr_info = QLabel("", ocr_card)
        self.ocr_info.setWordWrap(True)
        ocard_lay.addWidget(self.ocr_info)
        ocr_lay.addWidget(ocr_card)
        self.ocr_form_page = FormPage([
            Field("enabled", "启用 OCR", "bool"),
            Field("debounce_ms", "防抖(ms)", "int"),
            Field("region", "识别区域", "enum", ["client", "window", "screen"]),
            Field("max_width", "最大宽度(px)", "int"),
            Field("cache_ttl_ms", "缓存有效期(ms)", "int")],
            cfg.get("ocr", {}), margins=(0, 0, 0, 0))
        ocr_lay.addWidget(self.ocr_form_page, 1)
        hint = QLabel("说明：安装包内置 RapidOCR 离线识别引擎；截图与 OCR 过程不会临时关闭 Easy-Tools 窗口的防捕获隐私属性。")
        hint.setWordWrap(True)
        hint.setObjectName("HintLabel")
        ocr_lay.addWidget(hint)
        self.tabs.addTab(ocr_page, "OCR 设置")

        from .question_bank_page import LocalModelPage, QuestionBankPage
        self.question_bank_page = QuestionBankPage(
            cfg.get("question_banks", []), self,
            answer_question=getattr(self.service, "answer_question", None),
            answer_content_only=cfg.get("llm", {}).get("answer_content_only", False))
        self.tabs.addTab(self.question_bank_page, "知识库")
        self.local_model_page = LocalModelPage(cfg.get("llm", {}), self.service.ccswitch_model, self)
        self.tabs.addTab(self.local_model_page, "本机模型")

        self.text_page = FormPage([
            Field("default_mode", "默认输入模式", "enum", ["paste", "type"],
                  "paste=写剪贴板再 Ctrl+V（兼容性最好）；type=逐字符拟人手打，Esc 可随时中断"),
            Field("speed_cps", "手打速度(字符/秒)", "int"),
            Field("jitter_ms", "手打随机抖动(ms)", "int"),
            Field("restore_clipboard", "粘贴后恢复原剪贴板", "bool",
                  hint="原剪贴板为图片/文件时自动跳过恢复，避免破坏用户数据"),
            Field("paste_restore_ms", "恢复延迟(ms)", "int"),
            Field("ensure_foreground", "输入前自动切回目标窗口", "bool")],
            cfg.get("text_input", {}), title="文本输入与拟人手打")
        self.tabs.addTab(self.text_page, "文本输入")

        self._build_data_tab()

    def _build_data_tab(self) -> None:
        tab = QWidget()
        lay = QVBoxLayout(tab)
        lay.setContentsMargins(22, 16, 22, 16)
        lay.setSpacing(10)

        card = QFrame(tab)
        card.setObjectName("Card")
        clay = QVBoxLayout(card)
        clay.setContentsMargins(16, 12, 16, 12)
        clay.setSpacing(6)
        clay.addWidget(QLabel("配置文件：%s" % config_path()))
        clay.addWidget(QLabel("数据目录：%s" % data_dir()))
        bar = QHBoxLayout()
        exp = QPushButton("导出配置", card)
        exp.clicked.connect(self.export_config)
        imp = QPushButton("导入配置", card)
        imp.clicked.connect(self.import_config)
        opendir = QPushButton("打开数据目录", card)
        opendir.clicked.connect(self.open_data_dir)
        for b in (exp, imp, opendir):
            bar.addWidget(b)
        bar.addStretch(1)
        clay.addLayout(bar)
        lay.addWidget(card)

        lay.addWidget(QLabel("配置预览（JSON）"))
        self.json_view = QTextBrowser(tab)
        lay.addWidget(self.json_view, 1)
        self.tabs.addTab(tab, "数据/导入导出")

    def _build_about_tab(self) -> None:
        tab = QWidget()
        lay = QVBoxLayout(tab)
        lay.setContentsMargins(24, 18, 24, 18)
        lay.setSpacing(14)

        hero = QFrame(tab)
        hero.setObjectName("Card")
        hlay = QVBoxLayout(hero)
        hlay.setContentsMargins(22, 20, 22, 20)
        hlay.setSpacing(8)
        title = QLabel(f"Easy-Tools v{__version__}", hero)
        title.setObjectName("TaskTitle")
        hlay.addWidget(title)
        desc = QLabel(
            "Windows 隐私优先的桌面效率工具 —— 集鼠标中键/侧键动作面板、纯内存剪贴板历史、"
            "屏幕贴图与取色、窗口置顶分屏、Word/Excel 本机处理、离线 OCR/知识库问答、"
            "自动化工作流与安全灰度增量更新于一体。",
            hero,
        )
        desc.setWordWrap(True)
        hlay.addWidget(desc)
        hlay.addWidget(QLabel(f"作者：{AUTHOR_NAME} <{AUTHOR_EMAIL}> · 许可证：Apache-2.0", hero))
        hlay.addWidget(QLabel(f"日志文件：{log_path()}", hero))

        links = QHBoxLayout()
        for label, url in (
            ("个人主页", HOMEPAGE_URL),
            ("GitHub 仓库", GITHUB_URL),
            ("Gitee 镜像", GITEE_URL),
            ("问题反馈 / 建议", ISSUES_URL),
        ):
            btn = QPushButton(label, hero)
            btn.clicked.connect(lambda _c=False, u=url: webbrowser.open(u))
            links.addWidget(btn)
        links.addStretch(1)
        hlay.addLayout(links)
        lay.addWidget(hero)

        priv = QFrame(tab)
        priv.setObjectName("PrivacyCard")
        play = QVBoxLayout(priv)
        play.setContentsMargins(18, 14, 18, 14)
        play.addWidget(QLabel("隐私承诺：默认全本机处理，不静默上传剪贴板/OCR/知识库内容；全部顶层窗口默认受 CapturePrivacyFilter 保护。", priv))
        priv.layout().itemAt(0).widget().setWordWrap(True)
        lay.addWidget(priv)
        lay.addStretch(1)
        self.tabs.addTab(tab, "关于与联系")

    def export_config(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "导出配置", "easy-tools-config.json",
                                              "JSON 文件 (*.json)")
        if not path:
            return
        with open(path, "w", encoding="utf-8") as f:
            f.write(self.store.export_json())
        self.status.setText("已导出到 %s" % path)

    def import_config(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "导入配置", "", "JSON 文件 (*.json)")
        if not path:
            return
        with open(path, "r", encoding="utf-8") as f:
            text = f.read()
        errs = self.store.import_json(text)
        if errs:
            QMessageBox.warning(self, "导入失败", "\n".join(errs))
            return
        self.reload_from_store()
        self.status.setText("已导入并立即生效")

    def open_data_dir(self) -> None:
        import os
        os.startfile(str(data_dir()))          # type: ignore[attr-defined]

    # ------------------------------------------------------------ 载入/保存
    @staticmethod
    def _panel_group_order(cfg):
        groups = list(cfg.get("panel", {}).get("group_order", ["效率工具", "文本输入"]))
        groups += [str(a.get("group") or "未分组") for a in cfg.get("actions", []) if a.get("zone", "public") == "public"]
        groups += ["▸ " + str(r.get("name", "")) for r in cfg.get("rules", [])]
        return list(dict.fromkeys(groups))

    def apply_theme(self, theme_name: str | None = None) -> None:
        t = theme_name or self.store.section("panel", {}).get("theme", "light")
        self.setStyleSheet(theme.settings_qss(t))
        self.tabs.refresh_icons(t)
        app = QApplication.instance()
        if app is not None:
            theme.apply_application_theme(app, t)

    def reload_from_store(self) -> None:
        cfg = self.store.get()
        self.apply_theme(cfg.get("panel", {}).get("theme", "light"))
        self.reminders_page.set_rows(cfg.get("reminders", []))
        priv_on = bool(cfg.get("privacy", {}).get("exclude_from_capture", True))
        self.tabs.privacy_status.setText("隐私模式 · 已开启" if priv_on else "隐私模式 · 已关闭")
        self.tabs.privacy_status.setProperty("active", "true" if priv_on else "false")
        self.tabs.privacy_status.style().unpolish(self.tabs.privacy_status)
        self.tabs.privacy_status.style().polish(self.tabs.privacy_status)
        self._refresh_privacy_diag()

        self.action_editor.set_rows(cfg.get("actions", []))
        self.snippet_editor.set_rows(cfg.get("snippets", []))
        self.rule_editor.set_rows(cfg.get("rules", []))
        self._chain_rows = [dict(c) for c in cfg.get("chains", [])]
        self._rebuild_chain_list()
        trigger_flat = self._trigger_form_cfg(cfg)
        for k, _get, setter in self.trigger_page._getters:
            if k in trigger_flat:
                setter(trigger_flat[k])
        for page, key in (
            (self.panel_page, "panel"),
            (self.ocr_form_page, "ocr"),
            (self.text_page, "text_input"),
            (self.privacy_page, "privacy"),
            (self.clipboard_history_page, "clipboard_history"),
        ):
            for k, _get, setter in page._getters:
                if k in cfg.get(key, {}):
                    setter(cfg[key][k])
        for key, _get, setter in self.performance_page._getters:
            setter(cfg.get("performance", {}).get(key, 5 if key == "model_idle_minutes" else True))
        for k, _get, setter in self.group_order_page._getters:
            if k == "group_order":
                setter(self._panel_group_order(cfg))
        self.question_bank_page.set_rows(cfg.get("question_banks", []))
        self.question_bank_page.answer_content_only.setChecked(bool(cfg.get("llm", {}).get("answer_content_only", False)))
        self.local_model_page.set_settings(cfg.get("llm", {}))
        self.update_page.set_settings(cfg.get("updates", {}))
        st = self.service.ocr.status()
        self.ocr_info.setText(
            "后端：%s ｜ 状态：%s ｜ 原因：%s ｜ 已识别字数：%s ｜ 上次耗时：%s ms" % (
                st.get("backend"), "就绪" if st.get("ready") else "不可用",
                st.get("reason"), st.get("text_len"), st.get("last_duration_ms")))
        self.json_view.setPlainText(json.dumps(cfg, ensure_ascii=False, indent=2))
        self.status.setText(self.service.status_text())

    def _collect(self) -> Dict[str, Any]:
        cfg = self.store.get()
        actions = self.action_editor.rows()
        for a in actions:
            p = a.get("params")
            if isinstance(p, str):
                p = p.strip()
                p = json.loads(p) if p else {}
                if not isinstance(p, dict):
                    raise ValueError("动作「%s」的参数必须为 JSON 对象" % a.get("name", a.get("id", "")))
                a["params"] = p
            elif not isinstance(p, dict):
                a["params"] = {}
            a.setdefault("order", 100)
        cfg["actions"] = actions
        cfg["snippets"] = self.snippet_editor.rows()
        rules = self.rule_editor.rows()
        for r in rules:
            ids = r.get("action_ids") or []
            if ids and isinstance(ids[0], str) and "（" in ids[0]:
                r["action_ids"] = [x.rsplit("（", 1)[-1].rstrip("）") for x in ids]
        cfg["rules"] = rules
        cfg["chains"] = self._chain_rows
        cfg["reminders"] = self.reminders_page.collect()
        cfg["performance"] = self.performance_page.collect()
        cfg["clipboard_history"] = self.clipboard_history_page.collect()
        cfg["updates"] = self.update_page.collect()

        trigger = self.trigger_page.collect()
        hk_enabled = bool(trigger.pop("hotkey_panel_enabled", False))
        hk_combo = str(trigger.pop("hotkey_panel_combo", "")).strip().lower()
        clip_enabled = bool(trigger.pop("hotkey_clip_enabled", False))
        clip_combo = str(trigger.pop("hotkey_clip_combo", "")).strip().lower()
        from ..win32.input import parse_combo
        for enabled, combo, label in (
            (hk_enabled, hk_combo, "呼出热键"),
            (clip_enabled, clip_combo, "剪贴板历史热键"),
        ):
            if enabled and combo:
                try:
                    parse_combo(combo)
                except Exception as e:
                    raise ValueError("%s「%s」无法解析：%s" % (label, combo, e))

        hotkeys = [dict(h) for h in (cfg.get("trigger", {}).get("hotkeys") or [])]

        def _upsert_hk(hid: str, name: str, en: bool, combo: str, default_combo: str) -> None:
            for h in hotkeys:
                if h.get("id") == hid:
                    h["enabled"] = bool(en)
                    if combo:
                        h["combo"] = combo
                    return
            hotkeys.append({"id": hid, "name": name, "combo": combo or default_combo, "enabled": bool(en)})

        _upsert_hk("panel", "呼出面板", hk_enabled, hk_combo, "ctrl+alt+q")
        _upsert_hk("clipboard_history", "剪贴板历史", clip_enabled, clip_combo, "ctrl+shift+v")
        trigger["hotkeys"] = hotkeys
        cfg["trigger"] = trigger

        existing_favorites = list(cfg.get("panel", {}).get("favorites") or [])
        cfg["panel"] = self.panel_page.collect()
        cfg["panel"]["group_order"] = self.group_order_page.collect()["group_order"]
        cfg["panel"]["favorites"] = existing_favorites
        cfg["ocr"] = self.ocr_form_page.collect()
        cfg["text_input"] = self.text_page.collect()
        cfg["privacy"] = self.privacy_page.collect()
        cfg["question_banks"] = self.question_bank_page.collect()
        cfg["llm"] = self.local_model_page.collect()
        cfg["llm"]["answer_content_only"] = self.question_bank_page.answer_content_only.isChecked()
        return cfg

    def save(self) -> None:
        if getattr(self, "_saving", False):
            return
        try:
            cfg = self._collect()
        except Exception as e:
            QMessageBox.warning(self, "无法保存", "配置内容有误：%s" % e)
            return
        self._saving = True
        self.save_btn.setEnabled(False)
        self.reload_btn.setEnabled(False)
        self.tabs.setEnabled(False)
        self.status.setText("后台保存并应用配置中…")
        store = self.store
        if not submit(lambda: store.update(cfg), self._save_finished):
            self._saving = False
            self.save_btn.setEnabled(True)
            self.reload_btn.setEnabled(True)
            self.tabs.setEnabled(True)
            self.status.setText("后台任务较多，请稍后保存。")

    @Slot(object, str)
    def _save_finished(self, errors, error):
        self._saving = False
        self.save_btn.setEnabled(True)
        self.reload_btn.setEnabled(True)
        self.tabs.setEnabled(True)
        if error or errors:
            detail = error or "；".join(errors)
            self.status.setText("未保存：" + detail)
            QMessageBox.warning(self, "配置未保存", detail)
            return
        self.reload_from_store()
        self.status.setText("已保存并立即生效 ｜ " + self.service.status_text())


if __name__ == "__main__":
    print("settings 是 UI 模块，需在 Qt 环境中使用")
