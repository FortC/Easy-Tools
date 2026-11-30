"""隐私保护型增量灰度更新中心（接入 DownloadCenter FastCDC 增量通道 + 0–100% 灰度放量）。"""
from __future__ import annotations

import os
import shutil
import subprocess
import webbrowser

from PySide6.QtCore import QTimer, Qt, Signal, Slot
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFrame,
                               QHBoxLayout, QLabel, QMessageBox, QPlainTextEdit,
                               QProgressBar, QPushButton, QVBoxLayout, QWidget)

from easy_tools import __version__
from easy_tools.core.paths import app_root, data_dir, is_frozen, resource_root
from easy_tools.core.update_client import (
    PUBLIC_UPDATE_URL,
    check_update,
    cohort_percent,
    normalize_channel,
    stage_update,
)


class SoftwareUpdatePage(QWidget):
    progress_changed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._task = None
        self._manager = parent.service.tasks
        self._store = parent.service.store
        self._service = parent.service
        self._candidate = None
        self._staged = None
        self._action = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 18, 24, 18)
        layout.setSpacing(14)

        # ---- 1. 版本与操作主卡片
        hero = QFrame(self)
        hero.setObjectName("Card")
        hero_lay = QVBoxLayout(hero)
        hero_lay.setContentsMargins(20, 18, 20, 18)
        hero_lay.setSpacing(10)

        top_row = QHBoxLayout()
        ver_col = QVBoxLayout()
        ver_col.setSpacing(4)
        self.current = QLabel(f"Easy-Tools v{__version__}", hero)
        self.current.setObjectName("TaskTitle")
        ver_col.addWidget(self.current)
        self.cohort_label = QLabel(
            f"本机匿名灰度分组：{cohort_percent():.2f}%（仅本地确定性计算，永不上传设备/账户标识）",
            hero,
        )
        self.cohort_label.setObjectName("HintLabel")
        self.cohort_label.setWordWrap(True)
        ver_col.addWidget(self.cohort_label)
        top_row.addLayout(ver_col, 1)

        self.check_button = QPushButton("立即检查灰度更新", hero)
        self.check_button.clicked.connect(self.check)
        self.install_button = QPushButton("下载并安装", hero)
        self.install_button.setObjectName("PrimaryButton")
        self.install_button.setEnabled(False)
        self.install_button.clicked.connect(self.install)
        self.cancel_button = QPushButton("取消", hero)
        self.cancel_button.setEnabled(False)
        self.cancel_button.clicked.connect(self._cancel_task)
        for btn in (self.check_button, self.install_button, self.cancel_button):
            top_row.addWidget(btn)
        hero_lay.addLayout(top_row)

        self.status = QLabel("点击「立即检查灰度更新」查询当前通道的灰度放量状态。", hero)
        self.status.setWordWrap(True)
        self.progress_changed.connect(self._on_progress_text, Qt.QueuedConnection)
        hero_lay.addWidget(self.status)

        self.progress = QProgressBar(hero)
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.hide()
        hero_lay.addWidget(self.progress)
        layout.addWidget(hero)

        # ---- 2. 灰度通道与策略配置卡片
        policy = QFrame(self)
        policy.setObjectName("Card")
        policy_lay = QVBoxLayout(policy)
        policy_lay.setContentsMargins(20, 14, 20, 14)
        policy_lay.setSpacing(10)

        sec_title = QLabel("灰度通道与检查策略", policy)
        sec_title.setObjectName("SectionTitle")
        policy_lay.addWidget(sec_title)

        row = QHBoxLayout()
        row.addWidget(QLabel("更新通道：", policy))
        self.channel_box = QComboBox(policy)
        self.channel_box.addItem("稳定通道（stable · 推荐）", "stable")
        self.channel_box.addItem("体验通道（beta · 尝鲜）", "beta")
        row.addWidget(self.channel_box)
        row.addSpacing(18)
        self.auto_check_box = QCheckBox("启动后静默检查灰度更新（隐私模式下不弹系统气泡）", policy)
        row.addWidget(self.auto_check_box, 1)
        policy_lay.addLayout(row)

        rollout_row = QHBoxLayout()
        self.rollout_label = QLabel("当前通道放量进度：待查询", policy)
        self.rollout_label.setObjectName("HintLabel")
        rollout_row.addWidget(self.rollout_label)
        self.rollout_bar = QProgressBar(policy)
        self.rollout_bar.setRange(0, 100)
        self.rollout_bar.setValue(0)
        self.rollout_bar.setFixedWidth(180)
        rollout_row.addWidget(self.rollout_bar)
        rollout_row.addStretch(1)
        dl_btn = QPushButton("浏览器下载最新安装包", policy)
        dl_btn.setObjectName("QuietButton")
        dl_btn.clicked.connect(
            lambda: webbrowser.open(f"{PUBLIC_UPDATE_URL}/v1/installer/easy-tools/windows-x64/latest")
        )
        rollout_row.addWidget(dl_btn)
        policy_lay.addLayout(rollout_row)
        layout.addWidget(policy)

        # ---- 3. 更新说明与隐私保证卡片
        notes_card = QFrame(self)
        notes_card.setObjectName("Card")
        notes_lay = QVBoxLayout(notes_card)
        notes_lay.setContentsMargins(20, 14, 20, 14)
        notes_lay.setSpacing(8)
        notes_title = QLabel("版本更新日志", notes_card)
        notes_title.setObjectName("SectionTitle")
        notes_lay.addWidget(notes_title)
        self.notes_view = QPlainTextEdit(notes_card)
        self.notes_view.setReadOnly(True)
        self.notes_view.setMaximumHeight(120)
        self.notes_view.setPlaceholderText("检查到新版本后将在此展示更新要点与增量复用说明…")
        notes_lay.addWidget(self.notes_view)

        privacy_note = QLabel(
            "安全与隐私说明：全链路 HTTPS 校验证书与 FastCDC SHA-256 内容块哈希；"
            "仅下载差异内容块并在主程序退出后由独立更新助手原子替换；"
            "配置、题库与离线模型保存在用户目录中，升级全程完整保留。",
            notes_card,
        )
        privacy_note.setObjectName("HintLabel")
        privacy_note.setWordWrap(True)
        notes_lay.addWidget(privacy_note)
        layout.addWidget(notes_card, 1)

        self.set_settings(self._store.section("updates", {}))
        if not is_frozen():
            self.status.setText("当前为源码开发模式：可检查线上灰度状态，安装包替换仅在打包安装版执行。")
        else:
            QTimer.singleShot(350, self.check)

    def set_settings(self, cfg: dict | None) -> None:
        data = cfg or {}
        ch = normalize_channel(data.get("channel", "stable"))
        idx = self.channel_box.findData(ch)
        if idx >= 0:
            self.channel_box.setCurrentIndex(idx)
        self.auto_check_box.setChecked(bool(data.get("auto_check", True)))

    def collect(self) -> dict:
        return {
            "channel": normalize_channel(self.channel_box.currentData()),
            "auto_check": bool(self.auto_check_box.isChecked()),
        }

    def _selected_channel(self) -> str:
        return normalize_channel(self.channel_box.currentData())

    def _on_progress_text(self, text: str) -> None:
        self.status.setText(text)
        import re
        m = re.search(r"（(\d+)%）", text)
        if m:
            self.progress.setRange(0, 100)
            self.progress.setValue(int(m.group(1)))

    def _cancel_task(self) -> None:
        if self._task:
            self._manager.cancel(self._task)
            self.status.setText("正在停止更新任务…")

    def _start(self, action, manifest=None):
        if self._task:
            return
        self.check_button.setEnabled(False)
        self.install_button.setEnabled(False)
        self.cancel_button.setEnabled(True)
        self.progress.setRange(0, 0)
        self.progress.setValue(0)
        self.progress.show()
        self._action = action
        channel = self._selected_channel()
        from .task_bridge import submit_task
        progress = self.progress_changed.emit
        self._task = submit_task(
            self._manager,
            "检查灰度更新" if action == "check" else "下载增量更新",
            lambda cancel: check_update(__version__, channel=channel)
            if action == "check"
            else stage_update(manifest, progress, cancel),
            self._completed,
            key="software-update",
        )
        if not self._task:
            self._completed(None, "任务队列已满，请稍后重试")

    def check(self):
        self._candidate = None
        self._staged = None
        self.install_button.setText("下载并安装")
        self.status.setText(f"正在通过 HTTPS 检查 {self._selected_channel()} 通道灰度更新…")
        self._start("check")

    def install(self):
        if not is_frozen():
            QMessageBox.information(
                self,
                "源码开发模式",
                "源码开发模式不直接覆盖当前工作区目录；如需升级正式版，请运行安装版或点击「浏览器下载最新安装包」。",
            )
            return
        if self._staged:
            self._launch_helper()
            return
        if not self._candidate:
            return
        ver = self._candidate["manifest"]["version"]
        answer = QMessageBox.question(
            self,
            "安装灰度更新",
            f"将增量下载 Easy-Tools v{ver} 的差异内容块并校验 SHA-256。\n"
            "完成后主程序将短暂退出，由独立更新助手安全替换并自动重启（配置与数据保留）。\n\n是否继续？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        self.status.setText("正在准备增量灰度版本…")
        self._start("stage", self._candidate["manifest"])

    @Slot(object, str)
    def _completed(self, result, error):
        self._task = None
        self._finished(self._action, result, error)

    def _finished(self, action, result, error):
        self.progress.hide()
        self.check_button.setEnabled(True)
        self.cancel_button.setEnabled(False)
        if error:
            self.status.setText("更新检查/下载未完成，当前版本仍可正常使用：" + error)
            return
        if action == "check":
            rollout = int(result.get("rollout_percent", 0) or 0)
            self.rollout_bar.setValue(rollout)
            if result["status"] == "current":
                self._service.available_update = None
                latest = result.get("latest_version") or __version__
                self.rollout_label.setText(f"当前通道放量进度：{rollout}%（线上 v{latest}）" if rollout else "当前通道暂无更高版本")
                note = result.get("note") or f"当前已是最新版本（v{__version__}）。"
                self.status.setText(note)
                self.notes_view.setPlainText("")
            elif result["status"] == "not_in_cohort":
                self._service.available_update = None
                self.rollout_label.setText(
                    f"v{result['version']} 放量进度：{rollout}%（本机分组 {result['bucket_percent']:.2f}%）"
                )
                self.status.setText(
                    f"已检测到新版本 v{result['version']}（当前灰度放量 {rollout}%），"
                    f"本机匿名分组为 {result['bucket_percent']:.2f}%，暂未进入本轮灰度。"
                )
                self.notes_view.setPlainText(result.get("notes") or "暂无更新说明")
            else:
                self._candidate = result
                manifest = result["manifest"]
                self._service.available_update = {
                    "version": manifest["version"],
                    "rollout_percent": rollout,
                    "channel": result.get("channel", "stable"),
                }
                total_mb = sum(f["size"] for f in manifest["files"]) / (1024 * 1024)
                notes = manifest.get("notes") or "暂无更新说明"
                self.rollout_label.setText(
                    f"v{manifest['version']} 放量进度：{rollout}% · 本机已命中灰度！"
                )
                self.status.setText(
                    f"发现可升级版本 v{manifest['version']}（{result.get('channel', 'stable')} 通道 · 灰度 {rollout}% · "
                    f"完整包 {total_mb:.1f} MB，将自动复用本机已有内容块）"
                )
                self.notes_view.setPlainText(notes)
                self.install_button.setEnabled(True)
        else:
            self._staged = result
            dl_mb = result["downloaded_bytes"] / (1024 * 1024)
            full_mb = max(0.1, result["full_bytes"] / (1024 * 1024))
            saved_pct = max(0.0, (1.0 - result["downloaded_bytes"] / max(1, result["full_bytes"])) * 100.0)
            self.status.setText(
                f"增量下载与 SHA-256 校验完成：实际下载 {dl_mb:.1f} MB / 完整包 {full_mb:.1f} MB（节省 {saved_pct:.0f}% 流量），正在启动更新助手…"
            )
            self._launch_helper()

    def _launch_helper(self):
        packaged = resource_root() / "update" / "EasyToolsUpdater.exe"
        if not packaged.is_file():
            self.status.setText("当前安装缺少更新助手，请使用正式安装器升级到启用更新功能的版本。")
            self.install_button.setEnabled(False)
            return
        helper = data_dir() / "EasyToolsUpdater.exe"
        temp = helper.with_suffix(".tmp.exe")
        try:
            shutil.copy2(packaged, temp)
            os.replace(str(temp), str(helper))
            creationflags = (
                getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
                | getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
            )
            subprocess.Popen(
                [str(helper), "--apply", str(os.getpid()), str(app_root()), self._staged["stage"]],
                cwd=str(app_root()),
                close_fds=True,
                creationflags=creationflags,
            )
            app = QApplication.instance()
            if app is not None:
                QTimer.singleShot(0, app.quit)
        except Exception as exc:
            temp.unlink(missing_ok=True)
            self.status.setText(f"无法启动更新助手：{exc}。当前程序仍可正常使用。")
            self.install_button.setEnabled(True)
