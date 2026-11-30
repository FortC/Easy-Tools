"""对标 Quicker 的桌面效率动作集（窗口置顶/分屏/透明度、纯文本粘贴、剪贴板历史、贴图、取色、选中搜索、快捷键、媒体控制）。"""

from __future__ import annotations

import time
import webbrowser
from urllib.parse import quote_plus

from ...win32 import clipboard as clip
from ...win32 import input as winput
from ...win32 import window as w32
from .. import focus
from ..automation import input_transaction
from ..fuzzy import eval_quick_math
from ..log import get_logger
from .base import ActionContext, ActionResult, register

log = get_logger("quicker_actions")


def _resolve_target_hwnd(ctx: ActionContext) -> int:
    hwnd = ctx.target_hwnd or focus.target_hwnd() or 0
    if hwnd and not w32.is_our_window(hwnd):
        return int(hwnd)
    fg = w32.get_foreground()
    if fg.valid and not w32.is_our_window(fg.hwnd):
        return int(fg.hwnd)
    return 0


def _capture_selection_or_clipboard(ctx: ActionContext) -> str:
    """优先尝试复制目标窗口选中文本；未检测到新选区时回退读取当前剪贴板文本。"""
    before = clip.get_text()
    before_seq = clip.sequence_number()
    if focus.restore_to(ctx.target_hwnd, ctx.target_pid):
        try:
            winput.hotkey("ctrl+c")
            for _ in range(10):
                time.sleep(0.02)
                now = clip.get_text()
                if now is not None and (clip.sequence_number() != before_seq or now != before):
                    return now.strip()
        except Exception:
            log.debug("自动复制选区失败，回退剪贴板")
    return (before or "").strip()


@register("system.window_topmost", "窗口置顶切换",
          "将当前目标窗口置顶（Pin）或取消置顶，类似 Quicker 窗口置顶",
          chain_id="system.window_topmost")
def _window_topmost(ctx: ActionContext, params) -> ActionResult:
    hwnd = _resolve_target_hwnd(ctx)
    if not hwnd:
        return ActionResult.failure("未找到可置顶的目标窗口")
    ok, topmost = w32.toggle_topmost(hwnd)
    if not ok:
        return ActionResult.failure("窗口置顶切换失败（可能需要更高权限）")
    msg = "已将当前窗口置顶" if topmost else "已取消当前窗口置顶"
    ctx.message(msg)
    return ActionResult.success(msg, output="topmost" if topmost else "normal")


@register("system.window_opacity", "调节窗口透明度",
          "循环切换目标窗口透明度（100% → 85% → 70%）或设为指定值",
          chain_id="system.window_opacity",
          params=[{"name": "percent", "type": "int"}])
def _window_opacity(ctx: ActionContext, params) -> ActionResult:
    hwnd = _resolve_target_hwnd(ctx)
    if not hwnd:
        return ActionResult.failure("未找到可调节透明度的目标窗口")
    raw = (params or {}).get("percent")
    if raw is not None and str(raw).strip() != "":
        target = max(25, min(100, int(raw)))
    else:
        cur = w32.get_window_opacity(hwnd)
        if cur > 92:
            target = 85
        elif cur > 77:
            target = 70
        else:
            target = 100
    if not w32.set_window_opacity(hwnd, target):
        return ActionResult.failure("调节窗口透明度失败")
    msg = f"窗口不透明度已设为 {target}%"
    ctx.message(msg)
    return ActionResult.success(msg, output=str(target))


@register("system.window_snap", "窗口分屏/居中",
          "将当前窗口贴靠左半屏、右半屏、上半屏、下半屏、居中或最大化",
          chain_id="system.window_snap",
          params=[{"name": "mode", "type": "enum",
                   "options": ["left", "right", "top", "bottom", "center", "maximize"]}])
def _window_snap(ctx: ActionContext, params) -> ActionResult:
    hwnd = _resolve_target_hwnd(ctx)
    if not hwnd:
        return ActionResult.failure("未找到可分屏的目标窗口")
    mode = str((params or {}).get("mode") or "left").strip().lower()
    if not w32.snap_window(hwnd, mode):
        return ActionResult.failure(f"窗口分屏失败（模式：{mode}）")
    names = {
        "left": "左半屏", "right": "右半屏", "top": "上半屏",
        "bottom": "下半屏", "center": "屏幕居中", "maximize": "最大化",
    }
    msg = f"窗口已调整为{names.get(mode, mode)}"
    ctx.message(msg)
    return ActionResult.success(msg)


@register("system.send_hotkey", "发送快捷键",
          "切回目标窗口并发送指定组合键，如 ctrl+shift+t、win+d",
          chain_id="system.send_hotkey",
          params=[{"name": "combo", "type": "text"}])
@input_transaction
def _send_hotkey(ctx: ActionContext, params) -> ActionResult:
    combo = str((params or {}).get("combo") or "").strip().lower()
    if not combo:
        return ActionResult.failure("未配置快捷键组合")
    try:
        winput.parse_combo(combo)
    except Exception as exc:
        return ActionResult.failure(f"快捷键格式无效：{exc}")
    if ctx.target_hwnd:
        focus.restore_to(ctx.target_hwnd, ctx.target_pid)
        time.sleep(0.03)
    winput.hotkey(combo)
    ctx.message(f"已发送快捷键 {combo}")
    return ActionResult.success(f"已发送 {combo}")


_MEDIA_VK = {
    "play_pause": "media_play_pause",
    "next": "media_next",
    "prev": "media_prev",
    "mute": "volume_mute",
    "vol_up": "volume_up",
    "vol_down": "volume_down",
}


@register("system.media_control", "媒体与音量控制",
          "全局控制播放/暂停、切歌、静音和音量增减",
          chain_id="system.media_control",
          params=[{"name": "command", "type": "enum",
                   "options": ["play_pause", "next", "prev", "mute", "vol_up", "vol_down"]}])
def _media_control(ctx: ActionContext, params) -> ActionResult:
    cmd = str((params or {}).get("command") or "play_pause").strip().lower()
    vk_name = _MEDIA_VK.get(cmd)
    if not vk_name:
        return ActionResult.failure(f"未知媒体指令：{cmd}")
    winput.hotkey(vk_name, delay=0.005)
    labels = {
        "play_pause": "播放/暂停", "next": "下一曲", "prev": "上一曲",
        "mute": "静音切换", "vol_up": "调高音量", "vol_down": "降低音量",
    }
    msg = f"已执行媒体控制：{labels.get(cmd, cmd)}"
    ctx.message(msg)
    return ActionResult.success(msg)


@register("system.open_search", "选中文字网页搜索",
          "复制当前选中文本（或使用剪贴板），用自定义搜索引擎模板打开",
          chain_id=None,
          params=[{"name": "template", "type": "text"}])
def _open_search(ctx: ActionContext, params) -> ActionResult:
    template = str((params or {}).get("template") or "https://www.bing.com/search?q={query}").strip()
    query = _capture_selection_or_clipboard(ctx)
    if not query:
        return ActionResult.failure("未检测到选中文本或剪贴板文本")
    encoded = quote_plus(query[:500])
    url = template.replace("{query}", encoded) if "{query}" in template else (template + encoded)
    if not url.startswith(("http://", "https://")):
        return ActionResult.failure("搜索模板必须以 http:// 或 https:// 开头")
    try:
        webbrowser.open(url)
    except Exception as exc:
        return ActionResult.failure(f"打开搜索页面失败：{exc}")
    ctx.message("已使用浏览器搜索选中内容")
    return ActionResult.success("已打开搜索", output=url)


@register("system.quick_calc", "选中算式快速计算",
          "计算选中文本或剪贴板中的数学表达式，并将结果写回剪贴板",
          chain_id="system.quick_calc")
def _quick_calc(ctx: ActionContext, params) -> ActionResult:
    expr = str((params or {}).get("input") or "").strip()
    if not expr:
        expr = _capture_selection_or_clipboard(ctx)
    if not expr:
        return ActionResult.failure("未检测到可计算的表达式")
    ans = eval_quick_math("=" + expr.lstrip("="))
    if ans is None:
        return ActionResult.failure("当前文本不是合法的数学表达式")
    clip.set_text(ans)
    ctx.message(f"计算结果 {ans} 已写入剪贴板")
    return ActionResult.success(f"计算完成：{ans}", output=ans)


@register("clipboard.paste_plain", "纯文本无格式粘贴",
          "剥离富文本样式，将当前剪贴板内容以纯文本粘贴回目标窗口",
          chain_id=None)
@input_transaction
def _paste_plain(ctx: ActionContext, params) -> ActionResult:
    text = clip.get_text()
    if not text:
        return ActionResult.failure("剪贴板中没有文本内容")
    if not focus.restore_to(ctx.target_hwnd, ctx.target_pid):
        return ActionResult.failure("无法切回目标窗口，未执行纯文本粘贴")
    ok = winput.paste_text(text, restore_snapshot=None, restore=False)
    if not ok:
        return ActionResult.failure("纯文本粘贴失败")
    ctx.message(f"已纯文本粘贴 {len(text)} 字符")
    return ActionResult.success("纯文本粘贴完成", output=text)


@register("clipboard.history", "打开剪贴板历史",
          "弹出隐私受保护的本地内存剪贴板历史面板（支持搜索、置顶、纯文本粘贴）",
          chain_id=None)
def _clipboard_history(ctx: ActionContext, params) -> ActionResult:
    cb = getattr(ctx, "open_clipboard_history", None)
    if not cb:
        return ActionResult.failure("未接入剪贴板历史界面（无 UI 环境）")
    cb()
    return ActionResult.success("已打开剪贴板历史")


@register("screen.pin", "屏幕截图贴图",
          "框选屏幕区域后置顶悬浮显示（支持滚轮缩放，受隐私防捕获保护）",
          chain_id=None)
def _screen_pin(ctx: ActionContext, params) -> ActionResult:
    cb = getattr(ctx, "start_pin_capture", None)
    if not cb:
        return ActionResult.failure("未接入截图贴图界面（无 UI 环境）")
    cb()
    return ActionResult.success("已进入贴图框选模式")


@register("screen.color_picker", "屏幕吸管取色",
          "放大镜吸管拾取屏幕任意像素颜色（HEX / RGB / HSL），点击自动复制",
          chain_id=None)
def _color_picker(ctx: ActionContext, params) -> ActionResult:
    cb = getattr(ctx, "start_color_picker", None)
    if not cb:
        return ActionResult.failure("未接入屏幕取色界面（无 UI 环境）")
    cb()
    return ActionResult.success("已进入屏幕取色模式")


@register("system.toggle_theme", "切换深色/浅色主题",
          "即时在晨雾浅色与深空暗色主题之间切换",
          chain_id=None)
def _toggle_theme(ctx: ActionContext, params) -> ActionResult:
    cb = getattr(ctx, "toggle_theme", None)
    if cb:
        cb()
        return ActionResult.success("已切换界面主题")
    if ctx.store:
        panel = ctx.store.section("panel", {}) or {}
        cur = str(panel.get("theme") or "light")
        panel["theme"] = "dark" if cur == "light" else "light"
        ctx.store.patch("panel", panel)
        return ActionResult.success(f"主题已切换为 {panel['theme']}")
    return ActionResult.failure("无法切换主题")
