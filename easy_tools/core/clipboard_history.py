"""隐私优先的本地剪贴板历史管理器（纯内存默认、自动跳过密码管理器、绝不写日志正文）。

设计原则（严格遵守 docs/privacy-design.md）：
1. 默认仅在内存中保留最近记录，程序退出即自动清空，不静默落盘，不写入普通日志。
2. 遵循 Windows 剪贴板隐私标记（ExcludeClipboardContentFromMonitorProcessing /
   CanIncludeInClipboardHistory / Clipboard Viewer Ignore），同时跳过常见密码管理器进程。
3. 可随时一键暂停监听、删除单条、清空非置顶或全部条目。
4. 纯 Python 无 Qt 依赖，便于单元测试与跨线程订阅。
"""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional

from ..win32 import clipboard as clip
from ..win32 import window as w32
from .log import get_logger

log = get_logger("clipboard_history")

DEFAULT_IGNORED_PROCESSES = frozenset({
    "keepass.exe",
    "keepassxc.exe",
    "1password.exe",
    "bitwarden.exe",
    "enpass.exe",
    "lastpass.exe",
    "roboform.exe",
    "dashlane.exe",
    "credentialuibroker.exe",
    "consent.exe",
    "lockapp.exe",
})

MAX_ENTRY_CHARS = 200_000


@dataclass
class ClipboardEntry:
    id: str
    text: str
    created_at: float
    source_app: str = ""
    pinned: bool = False

    @property
    def preview(self) -> str:
        one_line = " ".join((self.text or "").split())
        return one_line if len(one_line) <= 120 else one_line[:120] + "…"

    @property
    def char_count(self) -> int:
        return len(self.text or "")

    @property
    def line_count(self) -> int:
        return (self.text or "").count("\n") + 1 if self.text else 0


class ClipboardHistoryService:
    """线程安全的本地内存剪贴板历史服务。"""

    def __init__(self, store=None) -> None:
        self.store = store
        self._lock = threading.RLock()
        self._entries: List[ClipboardEntry] = []
        self._paused: bool = False
        self._last_seq: int = -1
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._listeners: List[Callable[[], None]] = []

    # ------------------------------------------------------------ 配置读取
    def _cfg(self) -> dict:
        if self.store is None:
            return {}
        return self.store.section("clipboard_history", {}) or {}

    def enabled(self) -> bool:
        return bool(self._cfg().get("enabled", True))

    def max_items(self) -> int:
        try:
            return max(10, min(500, int(self._cfg().get("max_items", 60))))
        except (TypeError, ValueError):
            return 60

    def ignored_processes(self) -> set[str]:
        extra = self._cfg().get("ignore_processes") or []
        return set(DEFAULT_IGNORED_PROCESSES) | {str(p).strip().lower() for p in extra if str(p).strip()}

    # ------------------------------------------------------------ 生命周期
    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        try:
            self._last_seq = clip.sequence_number()
        except Exception:
            self._last_seq = -1

        def loop() -> None:
            while not self._stop.wait(0.45):
                try:
                    self.poll_once()
                except Exception:
                    log.debug("剪贴板历史轮询跳过异常")

        self._thread = threading.Thread(target=loop, name="clip-history", daemon=True)
        self._thread.start()
        log.info("剪贴板历史监听已启动（纯内存模式，自动跳过受保护来源）")

    def stop(self) -> None:
        self._stop.set()
        thread = self._thread
        if thread and thread is not threading.current_thread():
            thread.join(timeout=1.0)
        self._thread = None
        # 退出时主动清除内存历史，避免残留在进程退出前
        with self._lock:
            self._entries.clear()

    def subscribe(self, callback: Callable[[], None]) -> Callable[[], None]:
        with self._lock:
            self._listeners.append(callback)

        def unsub() -> None:
            with self._lock:
                if callback in self._listeners:
                    self._listeners.remove(callback)

        return unsub

    def _notify(self) -> None:
        with self._lock:
            callbacks = list(self._listeners)
        for cb in callbacks:
            try:
                cb()
            except Exception:
                log.debug("剪贴板历史订阅回调异常")

    # ------------------------------------------------------------ 监听与录入
    def poll_once(self) -> bool:
        """检查剪贴板序列号是否变化；返回是否录入了新条目。"""
        if self._paused or not self.enabled():
            return False
        seq = clip.sequence_number()
        if seq == self._last_seq:
            return False
        self._last_seq = seq
        if clip.is_sensitive_format():
            log.debug("跳过带系统隐私标记的剪贴板内容")
            return False
        fg = w32.get_foreground()
        proc = (fg.process or "").lower()
        if proc and proc in self.ignored_processes():
            log.debug("跳过受保护进程的剪贴板内容: %s", proc)
            return False
        text = clip.get_text()
        if not text or not text.strip():
            return False
        return self.record_text(text, source_app=proc)

    def record_text(self, text: str, source_app: str = "", pinned: bool = False) -> bool:
        """录入一条文本（自动去重并提升到顶部，不记录正文到日志）。"""
        if not text or len(text) > MAX_ENTRY_CHARS:
            return False
        now = time.time()
        with self._lock:
            existing = next((e for e in self._entries if e.text == text), None)
            if existing is not None:
                existing.created_at = now
                if source_app:
                    existing.source_app = source_app
                if pinned:
                    existing.pinned = True
                self._entries.remove(existing)
                self._entries.insert(0, existing)
            else:
                self._entries.insert(0, ClipboardEntry(
                    id=uuid.uuid4().hex[:12],
                    text=text,
                    created_at=now,
                    source_app=source_app,
                    pinned=pinned,
                ))
            self._trim_locked()
        self._notify()
        return True

    def _trim_locked(self) -> None:
        limit = self.max_items()
        pinned = [e for e in self._entries if e.pinned]
        regular = [e for e in self._entries if not e.pinned]
        keep_regular = max(0, limit - len(pinned))
        # 保持原有排序（置顶优先展示由 items() 排序处理）
        kept_ids = {e.id for e in pinned} | {e.id for e in regular[:keep_regular]}
        self._entries = [e for e in self._entries if e.id in kept_ids]

    # ------------------------------------------------------------ 查询与管理
    @property
    def paused(self) -> bool:
        return self._paused

    def set_paused(self, paused: bool) -> None:
        self._paused = bool(paused)
        if not self._paused:
            try:
                self._last_seq = clip.sequence_number()
            except Exception:
                pass
        self._notify()

    def items(self, query: str = "", pinned_only: bool = False) -> List[ClipboardEntry]:
        q = (query or "").strip().lower()
        with self._lock:
            snapshot = list(self._entries)
        # 置顶条目在前，各自按最近使用时间降序
        snapshot.sort(key=lambda e: (0 if e.pinned else 1, -e.created_at))
        out: List[ClipboardEntry] = []
        for entry in snapshot:
            if pinned_only and not entry.pinned:
                continue
            if q and q not in entry.text.lower() and q not in (entry.source_app or "").lower():
                continue
            out.append(entry)
        return out

    def get(self, entry_id: str) -> Optional[ClipboardEntry]:
        with self._lock:
            for e in self._entries:
                if e.id == entry_id:
                    return e
        return None

    def toggle_pin(self, entry_id: str) -> bool:
        with self._lock:
            for e in self._entries:
                if e.id == entry_id:
                    e.pinned = not e.pinned
                    self._notify()
                    return e.pinned
        return False

    def remove(self, entry_id: str) -> bool:
        with self._lock:
            before = len(self._entries)
            self._entries = [e for e in self._entries if e.id != entry_id]
            changed = len(self._entries) != before
        if changed:
            self._notify()
        return changed

    def clear(self, *, keep_pinned: bool = True) -> int:
        with self._lock:
            before = len(self._entries)
            self._entries = [e for e in self._entries if keep_pinned and e.pinned]
            removed = before - len(self._entries)
        if removed:
            self._notify()
        return removed

    def count(self) -> int:
        with self._lock:
            return len(self._entries)
