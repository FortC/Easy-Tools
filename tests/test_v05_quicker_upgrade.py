"""v0.5.0 全面升级回归测试：Quicker 核心效率、隐私保护红线、主题 UI 与灰度更新。"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QPoint
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

from easy_tools.config.schema import load_defaults, normalize, validate
from easy_tools.core.actions.base import ActionContext, run_action
from easy_tools.core.actions.processors import get_processor
from easy_tools.core.app import AppService
from easy_tools.core.clipboard_history import ClipboardHistoryService
from easy_tools.core.config_store import ConfigStore
from easy_tools.core.fuzzy import eval_quick_math, fuzzy_score, pinyin_initials
from easy_tools.core.privacy import notifications_allowed
from easy_tools.core.update_client import (
    PUBLIC_UPDATE_URL,
    UpdateAPI,
    _cohort_bucket,
    check_update,
    cohort_percent,
)
from easy_tools.ui import theme
from easy_tools.ui.capture_privacy import CapturePrivacyFilter
from easy_tools.ui.clipboard_popup import ClipboardHistoryPopup
from easy_tools.ui.color_picker import format_color
from easy_tools.ui.panel import ActionPanel
from easy_tools.ui.pin_window import PinnedImageWindow
from easy_tools.ui.settings import SettingsWindow
from easy_tools.win32.window import WindowInfo

_app = QApplication.instance() or QApplication([])


def test_pinyin_fuzzy_search_and_safe_math():
    assert pinyin_initials("记事本") == "jsb"
    assert pinyin_initials("截图提问") == "jttw"
    assert fuzzy_score("jsb", "记事本", "快捷打开") > 0
    assert fuzzy_score("jt", "截图提问", "截图") > 0
    assert fuzzy_score("xyzzy", "记事本", "快捷打开") == 0

    assert eval_quick_math("128 * 3.5") == "448"
    assert eval_quick_math("= (100 + 20) / 3") == "40"
    assert eval_quick_math("= sqrt(144) + 8") == "20"
    assert eval_quick_math("2^10") == "1024"
    # 纯数字不带 = 不误触发计算器
    assert eval_quick_math("12345") is None
    # 拒绝任意代码执行
    assert eval_quick_math("=__import__('os').system('echo 1')") is None


def test_quicker_processors_roundtrip():
    assert get_processor("text.url_decode").run(
        get_processor("text.url_encode").run("你好 Easy-Tools", {})
    ) == "你好 Easy-Tools"
    encoded = get_processor("text.base64_encode").run("隐私优先", {})
    assert get_processor("text.base64_decode").run(encoded, {}) == "隐私优先"
    pretty = get_processor("text.json_format").run('{"a":1,"b":"中文"}', {"indent": 2})
    assert '"中文"' in pretty and "\n" in pretty
    assert get_processor("text.json_minify").run(pretty, {}) == '{"a":1,"b":"中文"}'
    summary = get_processor("text.hash_summary").run("abc", {})
    assert "MD5:" in summary and "SHA-256:" in summary
    assert get_processor("text.sort_lines").run("c\na\nb\n", {}) == "a\nb\nc"
    assert get_processor("text.line_numbers").run("a\nb", {"start": 1, "sep": ". "}) == "1. a\n2. b"
    assert "中文汉字：2" in get_processor("text.word_count").run("你好 world", {})
    assert get_processor("text.extract_urls").run("看 https://www.clblog.online/dl 和 https://github.com/FortC", {}) == (
        "https://www.clblog.online/dl\nhttps://github.com/FortC"
    )


def test_clipboard_history_respects_privacy_and_password_managers(tmp_path):
    store = ConfigStore(tmp_path / "config.json")
    store.reload()
    hist = ClipboardHistoryService(store)

    # 正常文本录入与去重置顶
    assert hist.record_text("hello world", source_app="notepad.exe")
    assert hist.record_text("second item", source_app="code.exe")
    assert hist.count() == 2
    first_id = hist.items()[0].id
    assert hist.toggle_pin(first_id) is True
    removed = hist.clear(keep_pinned=True)
    assert removed == 1
    assert hist.count() == 1

    # 检测到系统敏感格式标记时必须跳过
    with patch("easy_tools.core.clipboard_history.clip.sequence_number", return_value=99), \
         patch("easy_tools.core.clipboard_history.clip.is_sensitive_format", return_value=True), \
         patch("easy_tools.core.clipboard_history.clip.get_text", side_effect=AssertionError("must not read")):
        assert hist.poll_once() is False

    # 密码管理器前台进程必须跳过
    with patch("easy_tools.core.clipboard_history.clip.sequence_number", return_value=100), \
         patch("easy_tools.core.clipboard_history.clip.is_sensitive_format", return_value=False), \
         patch("easy_tools.core.clipboard_history.w32.get_foreground", return_value=WindowInfo(hwnd=1, process="keepassxc.exe")), \
         patch("easy_tools.core.clipboard_history.clip.get_text", side_effect=AssertionError("must not read")):
        assert hist.poll_once() is False


def test_quicker_actions_dispatch_and_color_format():
    assert format_color(37, 99, 235)["hex"] == "#2563EB"
    assert format_color(37, 99, 235)["rgb"] == "rgb(37, 99, 235)"

    called = []
    ctx = ActionContext(
        open_clipboard_history=lambda: called.append("clip"),
        start_pin_capture=lambda: called.append("pin"),
        start_color_picker=lambda: called.append("color"),
        toggle_theme=lambda: called.append("theme"),
    )
    assert run_action("clipboard.history", ctx, {}).ok
    assert run_action("screen.pin", ctx, {}).ok
    assert run_action("screen.color_picker", ctx, {}).ok
    assert run_action("system.toggle_theme", ctx, {}).ok
    assert called == ["clip", "pin", "color", "theme"]

    # 快速算式计算
    with patch("easy_tools.core.actions.quicker_actions.clip.set_text", return_value=True) as set_txt:
        res = run_action("system.quick_calc", ActionContext(), {"input": "25 * 4 + 8"})
        assert res.ok and res.output == "108"
        set_txt.assert_called_once_with("108")


def test_grayscale_updater_works_without_company_cert_and_keeps_cohort_local(tmp_path):
    # 即使缺少公司内网自签根证书，UpdateAPI 仍能通过公网 HTTPS 端点构造成功
    with patch("easy_tools.core.update_client.resource_root", return_value=tmp_path):
        api = UpdateAPI()
        assert any(url == PUBLIC_UPDATE_URL for url, _scope, _t, _op in api._openers)

    # 确定性分桶：单调性（10% 命中者在 50% 依然命中），0% 永不命中，100% 全员命中
    dev = "11111111-2222-4333-8444-555555555555"
    b = _cohort_bucket(dev)
    assert 0 <= b < 10000
    assert cohort_percent(dev) == b / 100.0

    fake_manifest = {
        "schema": 1,
        "app": "easy-tools",
        "platform": "windows-x64",
        "channel": "stable",
        "version": "0.9.9",
        "notes": "灰度测试版本",
        "rollout_percent": 0,
        "files": [{"path": "Easy-Tools.exe", "size": 4, "sha256": "a" * 64,
                   "chunks": [{"sha256": "b" * 64, "size": 4}]}],
    }
    requested_paths = []

    def fake_request(self, path, binary=False):
        requested_paths.append(path)
        return dict(fake_manifest)

    with patch.object(UpdateAPI, "__init__", return_value=None), \
         patch.object(UpdateAPI, "request", fake_request):
        r0 = check_update("0.5.0", device_id=dev, channel="stable")
        assert r0["status"] == "not_in_cohort"
        # 确认设备 ID 从未拼进请求路径
        assert all(dev not in p for p in requested_paths)

        fake_manifest["rollout_percent"] = 100
        r100 = check_update("0.5.0", device_id=dev, channel="stable")
        assert r100["status"] == "available"
        assert r100["manifest"]["version"] == "0.9.9"


def test_all_new_windows_inherit_capture_privacy_and_theme_roundtrip(tmp_path):
    store = ConfigStore(tmp_path / "config.json")
    store.reload()
    svc = AppService(store)
    calls = []
    privacy = CapturePrivacyFilter(_app, store, setter=lambda hwnd, enabled: calls.append((hwnd, enabled)) or True)

    panel = ActionPanel(svc)
    settings = SettingsWindow(svc)
    clip_popup = ClipboardHistoryPopup(svc.clipboard_history, store)
    img = QImage(64, 48, QImage.Format_RGB32)
    img.fill(QColor("#2563eb"))
    pin_win = PinnedImageWindow(img, QPoint(100, 100))

    try:
        assert notifications_allowed(store.get()) is False  # 默认隐私模式屏蔽托盘通知
        panel.open_at(240, 240)
        settings.show()
        clip_popup.open_popup()
        pin_win.show()
        _app.processEvents()

        protected_hwnds = {h for h, enabled in calls if enabled}
        for w in (panel, settings, clip_popup, pin_win):
            assert int(w.winId()) in protected_hwnds

        # 暗色与浅色主题均可无错渲染并保留隐私保护
        assert theme.palette("dark")["mode"] == "dark"
        assert theme.palette("light")["mode"] == "light"
        assert "QCheckBox::indicator:checked" in theme.settings_qss("dark")
        settings.apply_theme("dark")
        assert settings.tabs.select_by_title("软件更新") is True
        assert settings.tabs.currentWidget() is settings.update_page

        # 置顶常用动作闭环
        assert svc.toggle_favorite("open.notepad") is True
        assert "常用置顶" in svc.public_groups()
        assert svc.toggle_favorite("open.notepad") is False
    finally:
        for w in (panel, settings, pin_win):
            w.hide()
            w.close()
            w.deleteLater()
        clip_popup.hide()
        clip_popup.shutdown()
        privacy.close()
        svc.tasks.shutdown(timeout=1)
        _app.processEvents()
        _app.sendPostedEvents(None, QEvent.DeferredDelete)
        _app.processEvents()


def test_defaults_and_theme_schema_validation():
    cfg = load_defaults()
    assert validate(cfg) == []
    for t in ("light", "dark", "system"):
        c = normalize({"panel": {"theme": t}})
        assert c["panel"]["theme"] == t
        assert validate(c) == []
