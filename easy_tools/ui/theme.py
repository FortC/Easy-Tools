"""Easy-Tools 统一视觉设计系统（Fluent Light / Obsidian Dark + 分类语义色）。

设计原则：
1. 层次克制：以微暖灰底（#F4F7FB / #0F1521）衬托纯色浮层卡片，取消粗重边框，改用细腻描边与柔和留白；
2. 高可读对比度：严格区分主标题、正文、辅助说明与状态标签，在浅色与深色模式下均清晰锐利；
3. 语义色彩体系：不同动作分类配备专属柔和图标底色，隐私防护状态常驻翡翠绿视觉徽章；
4. 全量显式 QPalette + QSS：防止 Windows 系统深色模式洗白或冲淡弹窗控件。
"""

from __future__ import annotations

import sys
from pathlib import Path

LIGHT = {
    "mode": "light",
    "bg": "#f4f7fb",
    "bg_soft": "#ffffff",
    "surface": "#ffffff",
    "surface_alt": "#f8fafc",
    "sidebar": "#eef2f8",
    "cell": "#ffffff",
    "cell_hover": "#f0f6ff",
    "border": "#dce4f0",
    "border_strong": "#c2cfe0",
    "text": "#0f172a",
    "text_secondary": "#334155",
    "text_dim": "#64748b",
    "accent": "#2563eb",
    "accent_hover": "#1d4ed8",
    "accent_pressed": "#1e40af",
    "accent_soft": "#eaf2ff",
    "accent_ring": "#93c5fd",
    "group": "#64748b",
    "shadow": "#0f172a",
    "privacy_bg": "#ecfdf5",
    "privacy_border": "#a7f3d0",
    "privacy_text": "#047857",
    "warn_bg": "#fffbeb",
    "warn_border": "#fde68a",
    "warn_text": "#b45309",
    "danger_bg": "#fff1f2",
    "danger_border": "#fecdd3",
    "danger_text": "#be123c",
    "pill_bg": "#e8eef7",
    "pill_hover": "#dce6f4",
    "pill_text": "#334155",
    "table_alt": "#f8fafd",
    "table_header": "#f1f5fa",
    "disabled_bg": "#edf1f7",
    "disabled_text": "#94a3b8",
    "tooltip_bg": "#0f172a",
    "tooltip_text": "#f8fafc",
}

DARK = {
    "mode": "dark",
    "bg": "#0f1521",
    "bg_soft": "#161f30",
    "surface": "#161f30",
    "surface_alt": "#1b263b",
    "sidebar": "#111827",
    "cell": "#1a2438",
    "cell_hover": "#23314d",
    "border": "#26334d",
    "border_strong": "#37496b",
    "text": "#f1f5f9",
    "text_secondary": "#cbd5e1",
    "text_dim": "#94a3b8",
    "accent": "#3b82f6",
    "accent_hover": "#60a5fa",
    "accent_pressed": "#2563eb",
    "accent_soft": "#1b3358",
    "accent_ring": "#60a5fa",
    "group": "#94a3b8",
    "shadow": "#000000",
    "privacy_bg": "#0b2e26",
    "privacy_border": "#155e4c",
    "privacy_text": "#34d399",
    "warn_bg": "#33260f",
    "warn_border": "#6b4d16",
    "warn_text": "#fbbf24",
    "danger_bg": "#36131c",
    "danger_border": "#702437",
    "danger_text": "#fb7185",
    "pill_bg": "#1d293f",
    "pill_hover": "#263654",
    "pill_text": "#cbd5e1",
    "table_alt": "#131c2b",
    "table_header": "#1b263b",
    "disabled_bg": "#141d2c",
    "disabled_text": "#64748b",
    "tooltip_bg": "#f8fafc",
    "tooltip_text": "#0f172a",
}

_CATEGORY_ACCENTS_LIGHT = {
    "常用置顶": ("#d97706", "#fef3c7"),
    "效率工具": ("#4f46e5", "#eef2ff"),
    "文本输入": ("#0284c7", "#e0f2fe"),
    "快捷打开": ("#ea580c", "#ffedd5"),
    "截图": ("#059669", "#d1fae5"),
    "AI 问答": ("#7c3aed", "#ede9fe"),
    "事件链": ("#0d9488", "#ccfbf1"),
    "系统": ("#475569", "#e2e8f0"),
}

_CATEGORY_ACCENTS_DARK = {
    "常用置顶": ("#fbbf24", "#3b2c12"),
    "效率工具": ("#818cf8", "#232550"),
    "文本输入": ("#38bdf8", "#12324a"),
    "快捷打开": ("#fb923c", "#3e2414"),
    "截图": ("#34d399", "#0f3529"),
    "AI 问答": ("#a78bfa", "#2d204f"),
    "事件链": ("#2dd4bf", "#113635"),
    "系统": ("#94a3b8", "#243044"),
}


def detect_system_theme() -> str:
    """读取 Windows 系统浅/深色应用主题，非 Windows 或读取失败默认返回 light。"""
    if sys.platform == "win32":
        try:
            import winreg
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
            ) as key:
                val, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
                return "light" if int(val) else "dark"
        except Exception:
            return "light"
    return "light"


def resolve_theme_name(name: str | None) -> str:
    val = str(name or "light").strip().lower()
    if val == "system":
        return detect_system_theme()
    return "dark" if val == "dark" else "light"


def palette(name: str = "light") -> dict:
    return DARK if resolve_theme_name(name) == "dark" else LIGHT


def category_accent(group: str, zone: str = "public", theme_name: str = "light") -> tuple[str, str]:
    """返回 (图标前景色, 图标柔和背景色)。"""
    is_dark = resolve_theme_name(theme_name) == "dark"
    if zone == "context" or str(group or "").startswith("▸ "):
        return ("#f472b6", "#3d1a32") if is_dark else ("#db2777", "#fce7f3")
    table = _CATEGORY_ACCENTS_DARK if is_dark else _CATEGORY_ACCENTS_LIGHT
    clean = str(group or "").lstrip("▸ ").strip()
    if clean in table:
        return table[clean]
    return ("#60a5fa", "#1b3358") if is_dark else ("#2563eb", "#eaf2ff")


def qss(p: dict, extra: str = "") -> str:
    """动作面板与悬浮弹窗样式表。"""
    return f"""
    QWidget {{
        background: {p["bg"]};
        color: {p["text"]};
        font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
        font-size: 13px;
    }}
    QFrame#PanelRoot {{
        background: {p["bg"]};
        border: 1px solid {p["border_strong"]};
        border-radius: 16px;
    }}
    QWidget#PanelHeader {{ background: transparent; }}
    QLabel#PanelBrand {{
        background: transparent;
        color: {p["text"]};
        font-size: 14px;
        font-weight: 700;
        padding-left: 2px;
    }}
    QLabel#ContextBadge {{
        background: {p["accent_soft"]};
        color: {p["accent"]};
        border: 1px solid {p["border"]};
        border-radius: 9px;
        font-size: 11px;
        font-weight: 600;
        padding: 2px 8px;
    }}
    QLabel#PrivacyPill {{
        background: {p["privacy_bg"]};
        color: {p["privacy_text"]};
        border: 1px solid {p["privacy_border"]};
        border-radius: 9px;
        font-size: 11px;
        font-weight: 600;
        padding: 2px 8px;
    }}
    QLabel#PrivacyPill[active="false"] {{
        background: {p["warn_bg"]};
        color: {p["warn_text"]};
        border: 1px solid {p["warn_border"]};
    }}
    QPushButton#CategoryTab {{
        background: {p["pill_bg"]};
        color: {p["pill_text"]};
        border: 1px solid transparent;
        border-radius: 8px;
        padding: 5px 8px;
        font-size: 12px;
        font-weight: 600;
    }}
    QPushButton#CategoryTab:hover {{
        background: {p["pill_hover"]};
        color: {p["text"]};
    }}
    QPushButton#CategoryTab:checked {{
        background: {p["accent"]};
        color: #ffffff;
        border: 1px solid {p["accent"]};
    }}
    QPushButton#CategoryTab[context="true"] {{
        background: {p["accent_soft"]};
        color: {p["accent"]};
        border: 1px solid {p["accent_ring"]};
    }}
    QPushButton#CategoryTab[context="true"]:checked {{
        background: {p["accent"]};
        color: #ffffff;
        border: 1px solid {p["accent"]};
    }}
    QPushButton#PanelToolButton {{
        background: transparent;
        border: 1px solid transparent;
        border-radius: 7px;
        color: {p["text_dim"]};
        font-size: 13px;
        min-width: 24px;
        min-height: 24px;
        padding: 0;
    }}
    QPushButton#PanelToolButton:hover {{
        background: {p["pill_hover"]};
        color: {p["text"]};
    }}
    QPushButton#PanelToolButton:checked {{
        background: {p["accent_soft"]};
        color: {p["accent"]};
        border: 1px solid {p["accent_ring"]};
    }}
    QPushButton#UpdatePill {{
        background: {p["privacy_bg"]};
        color: {p["privacy_text"]};
        border: 1px solid {p["privacy_border"]};
        border-radius: 9px;
        font-size: 11px;
        font-weight: 600;
        padding: 2px 8px;
    }}
    QPushButton#UpdatePill:hover {{
        background: {p["accent_soft"]};
        color: {p["accent"]};
    }}
    QLineEdit {{
        background: {p["bg_soft"]};
        border: 1px solid {p["border_strong"]};
        border-radius: 10px;
        padding: 6px 12px;
        color: {p["text"]};
        selection-background-color: {p["accent"]};
        selection-color: #ffffff;
    }}
    QLineEdit:focus {{
        border-color: {p["accent"]};
    }}
    QFrame#CalcBanner {{
        background: {p["accent_soft"]};
        border: 1px solid {p["accent_ring"]};
        border-radius: 10px;
    }}
    QLabel#CalcResult {{
        background: transparent;
        color: {p["accent"]};
        font-size: 15px;
        font-weight: 700;
    }}
    QLabel#SearchHint {{
        color: {p["text_dim"]};
        font-size: 11px;
        padding: 1px 4px 0 4px;
        background: transparent;
    }}
    QLabel#GroupTitle {{
        color: {p["group"]};
        font-size: 11px;
        font-weight: 700;
        padding: 4px 4px 2px 4px;
        background: transparent;
    }}
    QFrame#Cell {{
        background: {p["cell"]};
        border: 1px solid {p["border"]};
        border-radius: 12px;
    }}
    QFrame#Cell:hover {{
        background: {p["cell_hover"]};
        border: 1px solid {p["accent"]};
    }}
    QFrame#Cell[selected="true"] {{
        background: {p["accent_soft"]};
        border: 1.5px solid {p["accent"]};
    }}
    QLabel#CellIcon {{
        background: transparent;
        border-radius: 9px;
        font-size: 19px;
    }}
    QLabel#CellName {{
        background: transparent;
        font-size: 11px;
        font-weight: 500;
        color: {p["text"]};
        padding: 0 2px;
    }}
    QLabel#CellKeycap {{
        background: {p["pill_bg"]};
        color: {p["text_dim"]};
        border-radius: 4px;
        font-size: 9px;
        font-weight: 700;
        padding: 0px;
    }}
    QPushButton#PagerButton {{
        background: {p["surface"]};
        color: {p["text_secondary"]};
        border: 1px solid {p["border"]};
        border-radius: 8px;
        padding: 4px 10px;
        font-size: 12px;
        font-weight: 600;
    }}
    QPushButton#PagerButton:hover {{
        background: {p["cell_hover"]};
        border-color: {p["accent"]};
        color: {p["accent"]};
    }}
    QPushButton#PagerButton:disabled {{
        color: {p["disabled_text"]};
        background: {p["disabled_bg"]};
        border-color: {p["border"]};
    }}
    QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
    QScrollBar:vertical {{ background: transparent; width: 7px; margin: 4px 1px; }}
    QScrollBar::handle:vertical {{ background: {p["border_strong"]}; border-radius: 3px; min-height: 28px; }}
    QScrollBar::handle:vertical:hover {{ background: {p["accent"]}; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
    QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
    QMenu {{
        background: {p["surface"]};
        color: {p["text"]};
        border: 1px solid {p["border_strong"]};
        border-radius: 10px;
        padding: 4px;
    }}
    QMenu::item {{
        padding: 6px 18px;
        border-radius: 6px;
    }}
    QMenu::item:selected {{
        background: {p["accent"]};
        color: #ffffff;
    }}
    QToolTip {{
        background: {p["tooltip_bg"]};
        color: {p["tooltip_text"]};
        border: 1px solid {p["border"]};
        border-radius: 6px;
        padding: 5px 8px;
    }}
    {extra}
    """


def settings_qss(theme_name: str = "light") -> str:
    """配置中心与对话框统一现代样式表（支持浅色/深色）。"""
    p = palette(theme_name)
    check_icon = (Path(__file__).parent / "assets" / "check.png").as_posix()
    return f"""
    QWidget {{
        background: {p["bg"]};
        color: {p["text"]};
        font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
        font-size: 13px;
    }}
    QDialog {{
        background: {p["bg"]};
    }}
    QFrame#SettingsSidebar {{
        background: {p["sidebar"]};
        border: none;
        border-right: 1px solid {p["border"]};
    }}
    QLabel#SettingsBrand {{
        color: {p["text"]};
        font-size: 16px;
        font-weight: 700;
        padding: 4px 10px 2px;
        background: transparent;
    }}
    QLabel#SettingsBrandSub {{
        color: {p["text_dim"]};
        font-size: 11px;
        padding: 0 10px 10px;
        background: transparent;
    }}
    QListWidget#SettingsNavigation {{
        background: transparent;
        border: none;
        outline: none;
        padding: 4px 6px;
    }}
    QListWidget#SettingsNavigation::item {{
        color: {p["text_secondary"]};
        border-radius: 9px;
        min-height: 36px;
        padding: 0 12px;
        margin: 2px 0;
        font-weight: 500;
    }}
    QListWidget#SettingsNavigation::item:hover {{
        background: {p["pill_hover"]};
        color: {p["text"]};
    }}
    QListWidget#SettingsNavigation::item:selected {{
        color: {p["accent"]};
        background: {p["accent_soft"]};
        border-left: 3px solid {p["accent"]};
        padding-left: 9px;
        font-weight: 700;
    }}
    QStackedWidget#SettingsPages {{
        background: {p["bg"]};
        border: none;
    }}
    QFrame#SettingsPageHeader {{
        background: {p["surface"]};
        border: none;
        border-bottom: 1px solid {p["border"]};
    }}
    QLabel#SettingsPageTitle {{
        color: {p["text"]};
        font-size: 18px;
        font-weight: 700;
        background: transparent;
    }}
    QLabel#SettingsPageSubtitle {{
        color: {p["text_dim"]};
        font-size: 12px;
        background: transparent;
    }}
    QTabWidget#ComprehensiveConfigurationTabs::pane {{
        border: none;
        background: {p["bg"]};
        padding-top: 4px;
    }}
    QTabWidget#ComprehensiveConfigurationTabs QTabBar {{
        background: {p["surface"]};
    }}
    QTabWidget#ComprehensiveConfigurationTabs QTabBar::tab {{
        background: transparent;
        color: {p["text_dim"]};
        border: none;
        border-bottom: 2px solid transparent;
        padding: 9px 14px;
        margin-right: 2px;
        font-size: 12px;
        font-weight: 600;
    }}
    QTabWidget#ComprehensiveConfigurationTabs QTabBar::tab:hover {{
        color: {p["text"]};
        background: {p["pill_bg"]};
        border-top-left-radius: 8px;
        border-top-right-radius: 8px;
    }}
    QTabWidget#ComprehensiveConfigurationTabs QTabBar::tab:selected {{
        color: {p["accent"]};
        border-bottom: 2px solid {p["accent"]};
        background: {p["accent_soft"]};
        border-top-left-radius: 8px;
        border-top-right-radius: 8px;
    }}
    QFrame#Card {{
        background: {p["surface"]};
        border: 1px solid {p["border"]};
        border-radius: 12px;
    }}
    QFrame#HighlightCard {{
        background: {p["accent_soft"]};
        border: 1px solid {p["accent_ring"]};
        border-radius: 12px;
    }}
    QFrame#PrivacyCard {{
        background: {p["privacy_bg"]};
        border: 1px solid {p["privacy_border"]};
        border-radius: 12px;
    }}
    QLabel {{ background: transparent; }}
    QLabel#HintLabel {{ color: {p["text_dim"]}; font-size: 12px; }}
    QLabel#SectionTitle {{ color: {p["text"]}; font-size: 15px; font-weight: 700; }}
    QLabel#PrivacyPill {{
        background: {p["privacy_bg"]};
        color: {p["privacy_text"]};
        border: 1px solid {p["privacy_border"]};
        border-radius: 9px;
        font-size: 11px;
        font-weight: 600;
        padding: 2px 9px;
    }}
    QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QTextBrowser, QDateTimeEdit, QTimeEdit {{
        background: {p["surface"]};
        border: 1px solid {p["border_strong"]};
        border-radius: 8px;
        padding: 6px 10px;
        selection-background-color: {p["accent"]};
        selection-color: #ffffff;
        color: {p["text"]};
    }}
    QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus,
    QPlainTextEdit:focus, QDateTimeEdit:focus, QTimeEdit:focus {{
        border: 1.5px solid {p["accent"]};
    }}
    QComboBox::drop-down {{
        border: none;
        width: 24px;
    }}
    QCheckBox {{
        background: transparent;
        spacing: 8px;
        color: {p["text_secondary"]};
        min-height: 24px;
    }}
    QCheckBox::indicator {{
        width: 18px;
        height: 18px;
        border: 1.5px solid {p["border_strong"]};
        border-radius: 5px;
        background: {p["surface"]};
    }}
    QCheckBox::indicator:hover {{
        border-color: {p["accent"]};
        background: {p["accent_soft"]};
    }}
    QCheckBox::indicator:checked {{
        background: {p["accent"]};
        border: 1.5px solid {p["accent"]};
        image: url("{check_icon}");
    }}
    QCheckBox::indicator:disabled {{
        background: {p["disabled_bg"]};
        border-color: {p["border"]};
    }}
    QPushButton {{
        background: {p["surface"]};
        border: 1px solid {p["border_strong"]};
        border-radius: 8px;
        padding: 7px 14px;
        font-weight: 600;
        color: {p["text"]};
    }}
    QPushButton:hover {{
        background: {p["cell_hover"]};
        border-color: {p["accent"]};
        color: {p["accent"]};
    }}
    QPushButton:pressed {{
        background: {p["accent_soft"]};
        border-color: {p["accent_pressed"]};
    }}
    QPushButton:focus, QPushButton:default {{
        border: 1.5px solid {p["accent"]};
    }}
    QPushButton#PrimaryButton {{
        background: {p["accent"]};
        color: #ffffff;
        border: 1px solid {p["accent"]};
        font-weight: 600;
        padding: 8px 18px;
    }}
    QPushButton#PrimaryButton:hover {{
        background: {p["accent_hover"]};
        border-color: {p["accent_hover"]};
        color: #ffffff;
    }}
    QPushButton#PrimaryButton:pressed {{
        background: {p["accent_pressed"]};
        color: #ffffff;
    }}
    QPushButton#DangerButton {{
        background: {p["danger_bg"]};
        color: {p["danger_text"]};
        border: 1px solid {p["danger_border"]};
    }}
    QPushButton#DangerButton:hover {{
        background: {p["danger_text"]};
        color: #ffffff;
    }}
    QPushButton#QuietButton {{
        background: transparent;
        border: 1px solid {p["border"]};
        color: {p["text_secondary"]};
    }}
    QPushButton#QuietButton:hover {{
        background: {p["pill_bg"]};
        color: {p["text"]};
    }}
    QTableWidget {{
        background: {p["surface"]};
        alternate-background-color: {p["table_alt"]};
        border: 1px solid {p["border"]};
        border-radius: 10px;
        gridline-color: {p["border"]};
        selection-background-color: {p["accent_soft"]};
        selection-color: {p["text"]};
    }}
    QTableWidget::item {{ padding: 6px 8px; }}
    QTableWidget::item:selected {{ background: {p["accent_soft"]}; color: {p["text"]}; }}
    QHeaderView::section {{
        background: {p["table_header"]};
        color: {p["text_secondary"]};
        border: none;
        border-bottom: 1px solid {p["border"]};
        padding: 9px 8px;
        font-weight: 700;
        font-size: 12px;
    }}
    QGroupBox {{
        background: {p["surface"]};
        border: 1px solid {p["border"]};
        border-radius: 12px;
        margin-top: 14px;
        padding: 12px;
        font-weight: 600;
    }}
    QGroupBox::title {{ subcontrol-origin: margin; left: 14px; padding: 0 6px; color: {p["text"]}; }}
    QFrame#SettingsFooter {{
        background: {p["surface"]};
        border-top: 1px solid {p["border"]};
    }}
    QLabel#SettingsStatus {{ color: {p["text_dim"]}; padding-left: 8px; font-size: 12px; }}
    QLabel#TaskTitle {{ font-size: 20px; font-weight: 700; color: {p["text"]}; padding: 2px 0; }}
    QLabel#PrivacyStatus {{
        color: {p["privacy_text"]};
        background: {p["privacy_bg"]};
        border: 1px solid {p["privacy_border"]};
        padding: 9px 11px;
        border-radius: 10px;
        font-size: 12px;
        font-weight: 600;
    }}
    QLabel#PrivacyStatus[active="false"] {{
        color: {p["warn_text"]};
        background: {p["warn_bg"]};
        border: 1px solid {p["warn_border"]};
    }}
    QListWidget {{
        background: {p["surface"]};
        border: 1px solid {p["border"]};
        border-radius: 10px;
        outline: none;
    }}
    QListWidget::item {{
        padding: 8px 10px;
        border-radius: 8px;
    }}
    QListWidget::item:selected {{
        background: {p["accent_soft"]};
        color: {p["text"]};
    }}
    QListWidget#OfficeToolList {{ border: none; background: transparent; outline: none; }}
    QListWidget#OfficeToolList::item {{
        background: {p["surface"]};
        border: 1px solid {p["border"]};
        border-radius: 10px;
        padding: 10px 14px;
        margin-bottom: 4px;
    }}
    QListWidget#OfficeToolList::item:hover {{
        background: {p["cell_hover"]};
        border-color: {p["accent_ring"]};
    }}
    QListWidget#OfficeToolList::item:selected {{
        background: {p["accent_soft"]};
        border-color: {p["accent"]};
        color: {p["text"]};
    }}
    QTreeWidget#WorkflowSteps {{
        background: {p["surface"]};
        border: 1px solid {p["border"]};
        border-radius: 10px;
        outline: none;
    }}
    QTreeWidget#WorkflowSteps::item {{
        padding: 10px 6px;
        border-bottom: 1px solid {p["border"]};
    }}
    QTreeWidget#WorkflowSteps::item:selected {{
        background: {p["accent_soft"]};
        color: {p["accent"]};
    }}
    QProgressBar {{
        background: {p["pill_bg"]};
        border: none;
        border-radius: 6px;
        height: 10px;
        text-align: center;
        color: {p["text"]};
    }}
    QProgressBar::chunk {{
        background: {p["accent"]};
        border-radius: 6px;
    }}
    QScrollBar:vertical {{ background: transparent; width: 8px; margin: 3px; }}
    QScrollBar::handle:vertical {{ background: {p["border_strong"]}; border-radius: 4px; min-height: 28px; }}
    QScrollBar::handle:vertical:hover {{ background: {p["accent"]}; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
    QScrollBar:horizontal {{ background: transparent; height: 8px; margin: 3px; }}
    QScrollBar::handle:horizontal {{ background: {p["border_strong"]}; border-radius: 4px; min-width: 28px; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; }}
    QPushButton:disabled, QPushButton#PrimaryButton:disabled,
    QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {{
        color: {p["disabled_text"]};
        background: {p["disabled_bg"]};
        border: 1px solid {p["border"]};
    }}
    QCheckBox:disabled, QLabel:disabled {{ color: {p["disabled_text"]}; }}
    QCheckBox::indicator:checked:disabled {{ background: {p["disabled_text"]}; border-color: {p["disabled_text"]}; }}
    QComboBox QAbstractItemView, QMenu {{
        background: {p["surface"]};
        color: {p["text"]};
        border: 1px solid {p["border_strong"]};
        border-radius: 8px;
        selection-background-color: {p["accent"]};
        selection-color: #ffffff;
    }}
    QMenu::item {{ padding: 6px 20px; border-radius: 5px; }}
    QMenu::item:selected {{ background: {p["accent"]}; color: #ffffff; }}
    QMenu::item:disabled {{ color: {p["disabled_text"]}; }}
    QToolTip {{
        background: {p["tooltip_bg"]};
        color: {p["tooltip_text"]};
        border: 1px solid {p["border"]};
        border-radius: 6px;
        padding: 5px 8px;
    }}
    """


def apply_application_theme(app, theme_name: str = "light") -> None:
    """显式设置全部 QPalette 角色与全局样式表，防止系统主题冲突。"""
    from PySide6.QtGui import QColor, QPalette

    p = palette(theme_name)
    colors = QPalette()
    roles = {
        QPalette.Window: p["bg"],
        QPalette.WindowText: p["text"],
        QPalette.Base: p["surface"],
        QPalette.AlternateBase: p["table_alt"],
        QPalette.Text: p["text"],
        QPalette.Button: p["surface"],
        QPalette.ButtonText: p["text"],
        QPalette.Highlight: p["accent"],
        QPalette.HighlightedText: "#ffffff",
        QPalette.PlaceholderText: p["text_dim"],
        QPalette.ToolTipBase: p["tooltip_bg"],
        QPalette.ToolTipText: p["tooltip_text"],
        QPalette.Link: p["accent"],
        QPalette.LinkVisited: p["accent_pressed"],
    }
    for role, color in roles.items():
        colors.setColor(role, QColor(color))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText, QPalette.PlaceholderText):
        colors.setColor(QPalette.Disabled, role, QColor(p["disabled_text"]))
    app.setPalette(colors)
    app.setStyleSheet(settings_qss(theme_name))
