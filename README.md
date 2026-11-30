# Easy-Tools

**把常用效率操作放到鼠标旁边，同时以隐私防捕获作为最高红线。**

Easy-Tools 是一款面向 Windows 的隐私优先桌面效率工作台：在任意应用中按下鼠标中键（或侧键 X1/X2、全局快捷键），即可在光标旁呼出 Fluent 风格的动作面板，完成 **剪贴板历史、纯文本粘贴、窗口置顶/分屏/透明度、屏幕贴图、屏幕吸管取色、拼音搜索与即时计算、Word/Excel 办公处理、截图 OCR 知识库问答、自动化工作流** 以及 **安全灰度增量更新**。

![Easy-Tools 浅色动作面板](docs/screenshots/action-panel.png)

![Easy-Tools 深空暗色面板](docs/screenshots/action-panel-dark.png)

## 核心特性

### 1. 隐私防捕获：最高优先级红线

- 开启隐私模式（默认开启）后，动作面板、配置中心、剪贴板历史、屏幕贴图、取色器、提醒与问答弹窗全部由全局 `CapturePrivacyFilter` 托管，通过 Windows DWM `SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE)` 请求从受支持的系统截图与录屏捕获中排除。
- Easy-Tools 内部发起截图、贴图、取色与 OCR 时，**绝不临时移除**自身窗口的防捕获属性；同时自动屏蔽系统托盘气泡通知。
- **能力边界说明**：该机制依赖受支持的 Windows / DWM 捕获接口，不承诺阻止直接读取进程内存、辅助功能接口（UIA）或物理摄像头拍屏。所有数据处理默认本机完成，不静默外发剪贴板、OCR 或知识库正文。

### 2. 对标 Quicker 的现代动作面板与交互

- **Fluent 浅色 / 深空暗色 / 跟随系统主题**：一套统一现代视觉设计语言，分类语义色彩图标徽章，顶栏直显前台软件上下文徽章与实时隐私防捕获护盾。
- **零摩擦快捷交互**：
  - **中文拼音首字母模糊搜索**：输入 `jsb` 即命中「记事本」，输入 `jtb` 即命中「剪贴板历史」。
  - **搜索框内联数学计算器**：直接输入 `128*3.5` 或 `=sqrt(144)+8`，按 `Enter` 一键复制结果。
  - **面板钉住（Pin）+ 滚轮翻页 + 右键置顶**：卡片支持 `1–9` 数字键直达、滚轮翻页、右键一键置顶到「常用置顶」分类。
- **智能场景识别**：自动识别当前前台软件（Word/WPS、Excel/WPS、浏览器、VS Code / IDEA / Cursor / Terminal 等），优先展示专属动作区。

### 3. 隐私优先纯内存剪贴板历史

- 纯内存驻留，程序退出即自动清空，**默认不落盘、绝不写日志正文**。
- 严格遵守 Windows 剪贴板隐私标记（`ExcludeClipboardContentFromMonitorProcessing` / `CanIncludeInClipboardHistory` / `Clipboard Viewer Ignore`），并内置自动跳过 KeePass、1Password、Bitwarden、Enpass、LastPass 等常见密码管理器。
- 支持实时搜索、置顶保留、一键纯文本无格式粘贴回原窗口、发送到 AI 提问、暂停监听与一键清空；可配置独立全局热键（默认 `ctrl+shift+v`）。

### 4. 屏幕贴图、吸管取色与窗口管理

- **屏幕贴图（Pin Image）**：框选屏幕任意区域置顶悬浮显示，支持拖动、滚轮 30%–350% 缩放、调节不透明度、右键本机 OCR 提取文字与双击/Esc 关闭，且受隐私防捕获保护。
- **屏幕吸管取色（Color Picker）**：11×11 实时像素放大镜，显示 HEX / RGB / HSL 色值，左键复制 HEX、`R` 复制 RGB。
- **窗口与全局效率动作**：窗口置顶切换、窗口透明度调节、左/右/上/下半屏与居中、纯文本粘贴、选中文字一键网页搜索、选中算式计算、发送自定义快捷键与媒体/音量控制。

### 5. Word / Excel 办公处理、开发者工具与工作流

- **本机办公与开发者处理器**：Word 段落整理、合并 PDF 断行、去列表编号、提取邮箱/网址、字数统计；Excel 单元格清理、去重、转置、向下填充、筛选、统计与 Markdown 互转；URL/Base64 编解码、JSON 美化/压缩、MD5/SHA-256 摘要与按行排序。
- **自动化工作流**：支持条件、循环、变量、Office 快捷键宏与独立进程受控 Python 节点（修改或导入后自动撤销授权，需显式二次确认）。
- **离线截图 OCR 与知识库问答**：内置 RapidOCR 与 Excel（`.xlsx`/`.xlsm`）/ Word（`.docx`）本机知识库检索，支持内置离线轻量模型或接入 CC Switch 模型配置。

### 6. 隐私保护型灰度增量更新

- 接入基于 FastCDC 内容定义分块 + SHA-256 校验的 HTTPS 更新服务，仅下载差异内容块并自动复用本机已有文件，大幅节省升级流量。
- **本机匿名确定性分桶**：灰度分组 ID 仅在本地随机生成并计算分桶，绝不上传机器名、Windows 账户或个人信息。
- 支持 `stable` / `beta` 通道切换、查看实时放量比例与版本日志、下载取消、以及启动后静默检查（隐私模式下仅显示面板徽章，不弹系统气泡）。

![配置中心工具管理](docs/screenshots/action-library.png)

## 安装与启动

### Windows 安装包（推荐）

下载最新安装包直链：[`Easy-Tools-Setup-0.5.0-Lite.exe`](https://www.clblog.online/dl/v1/installer/easy-tools/windows-x64/latest)

双击运行安装器，支持每用户静默目录安装与覆盖升级，完整保留 `%APPDATA%\Easy-Tools` 中的用户配置、知识库与离线模型。安装后常驻系统托盘，按鼠标中键即可呼出动作面板。

### 从源码运行

推荐在 Windows x64、Python 3.12 环境下运行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

### 构建目录版与安装包

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\.venv\Scripts\python.exe build.py --edition lite --no-smoke
.\.venv\Scripts\python.exe build_installer.py --edition lite
```

运行全量自动化测试：

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

## 联系作者

- 作者：**Caoyuhao** \<[1245507952@qq.com](mailto:1245507952@qq.com)\>
- 个人主页：[https://www.clblog.online](https://www.clblog.online)
- GitHub：[https://github.com/FortC/Easy-Tools](https://github.com/FortC/Easy-Tools)
- 问题反馈 / 功能建议：[GitHub Issues](https://github.com/FortC/Easy-Tools/issues)

## 许可

本项目采用 [Apache-2.0](LICENSE) 开源许可。内置模型及 llama.cpp 运行时另遵循各自的许可，详见 `models/` 与 `vendor/llama/` 目录；界面矢量图标源自 [Lucide](https://github.com/lucide-icons/lucide)（ISC 许可）。
