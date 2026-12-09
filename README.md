<div align="center">
  <h1>黑夜君临悬浮助手 · Fz3568 分支</h1>
  <p>《艾尔登法环 黑夜君临》桌面悬浮窗工具：计时、地图信息、商店速查、血量参考线与联机状态，随游戏自动启动。</p>
  <p><a href="#获取程序">获取 Windows 版</a> · <a href="README_en.md">English</a> · <a href="https://github.com/NeuraXmy/nightreign-overlay-helper">上游仓库</a></p>
</div>

本仓库是 [NeuraXmy/nightreign-overlay-helper](https://github.com/NeuraXmy/nightreign-overlay-helper) 的分支，目前基于上游 **v1.0.7**，并在其上增加了商店速查、随游戏启动、快捷开关和性能优化等功能（见[本分支新增](#本分支新增)）。**上游的发布版不包含这些功能。**

上游项目使用 **GPT-6.1-Sol** 辅助开发与翻译；本分支新增部分使用 **Claude** 辅助开发。

## 本分支新增

- **商店速查**：打开商人的商店菜单时，自动显示深夜模式商店速查表（按普通商店最后三个武器确认商店编号）；地图信息识别为大空洞时，额外显示大空洞金武商店对应武器表。菜单关闭后自动隐藏。识别依据是左上角的菜单图标与标题，首次使用需在商店菜单打开时录制一次，与游戏语言和分辨率无关。也可用快捷键手动显示，或在设置中预览并拖动两张速查表。
- **随黑夜君临自动启动**：在设置中开启后，程序通过 Windows 任务计划程序在开机登录时以管理员权限启动（不弹出授权提示），静默停留在托盘，等待游戏启动。
- **仅在游戏运行时工作**（默认开启）：游戏未运行时隐藏所有悬浮窗，暂停截图、音频采集、识别和快捷键，几乎不占用资源；游戏启动后自动恢复，地图识别和缩圈计时重新开始，无需手动操作。游戏启动／关闭时可显示托盘通知。
- **快捷开关**：在托盘菜单、任意悬浮窗的右键菜单、通用设置「快捷开关」或全局快捷键中切换：
  - 地图识别（种子识别）：关闭时只隐藏地图信息悬浮窗，后台仍识别地图，商店速查依靠它判断大空洞；首页开关才会完全停用。
  - 缩圈计时：直接启用／停用。
- **性能优化**：每帧检测的 CPU 开销约减半，空闲时定时器唤醒从每秒约 60 次降到约 1 次；游戏未运行时音频采集辅助程序不再反复启动，在托盘等待游戏时几乎不占 CPU。测量方法与结果见[进程内基准记录](docs/development/experiments/runtime-benchmark-2026-12-03.md)。
- **更准确的游戏检测**：只有 `nightreign.exe` 自己的窗口才算游戏，标题相同的浏览器或 Steam 页面不会误判。

## 全部功能

- **缩圈计时**：识别每天开始时的 DAY I / DAY II / DAY III 图标或其弹出的音效（地图或背包挡住横幅时也能切换天数），自动在悬浮窗显示缩圈倒计时，也可用快捷键手动计时。
- **雨中冒险计时**：检测血条颜色，进入雨中时倒计时，提示大幅受伤前的剩余时间；血条恢复正常颜色后自动停止。
- **绝招计时**：按下游戏内绝招按键且绝招图标亮起时，显示绝招生效时间倒计时。支持女爵、隐士、执行者、复仇者和学者。
- **异常量表计时**：检测异常量表，显示废弃物之王遗物词条提升攻击力的层数与下次检测倒计时。
- **地图信息**：识别特殊地形、夜王头像和据点类型，筛选地图种子并显示详细据点信息。支持所有地图（含 DLC）及隐藏夜王、隐藏地图详细信息事件，部分情况需手动筛选。操作地图按钮或手动筛选时游戏保持焦点，不打断操作。
- **商店速查**：见上文。
- **血量阈值标记**：检测血条长度，显示“血量不满时……”和“血量较低时……”词条的触发血量参考线。
- **十字准星**：在游戏画面中心显示可调大小与透明度、鼠标穿透的十字，辅助无锁定瞄准。
- **现实时间**：主悬浮窗可显示本机时间。
- **联机状态**：显示 Steam 联机队友的昵称、延迟、连接稳定度、公开游戏时长，点击名字进入 Steam 内置主页。
- **赛后点赞**：独立页面与限时窗口，名字打开主页，点赞按钮发送自定义留言；保留七天防重复与不确定结果保护。
- **语音播报**：多个功能均可设置语音播报提示。
- **CPU 核心分配**：大小核设备可让助手只使用效率核心。
- 程序还包含部分娱乐功能，例如“检测到队友倒地自动播放……”。

## 获取程序

本分支暂无发布版，可用以下任一方式获得 Windows 程序：

- **GitHub Actions**：在本仓库的 Actions 页面手动运行 **Build Windows ZIP** 工作流，完成后下载生成的 ZIP（保留 30 天）。
- **本地构建**：按下文 [Windows 构建](#windows-构建) 运行 `build.bat`，生成的程序位于 `dist/nightreign-overlay-helper/`。

上游 Release 页面的程序不含本分支新增功能。

## 使用方法

1. 完整解压程序。保留 EXE 同级的 `_internal/`、`bin/`、`third-party/` 等目录，不要单独移动 EXE。程序自带 Python 和 .NET 运行库，无需另行安装。
2. 双击 `nightreign-overlay-helper.exe`，按提示授予管理员权限。使用联机状态功能前，请先登录 Steam。首次打开主界面时，建议按提示执行截图方式检测：DirectX 类截图方式明显比默认的兼容模式省资源，多屏时尤其如此。
3. 将游戏设为窗口化或无边框窗口化。Windows 下未手动标定的区域自动适配 16:9 游戏窗口；手动标定后优先使用手动数据。按各功能页面的“教程”选择游戏语言、配置快捷键，必要时手动调整区域。
4. 希望随游戏自动启动时，在「设置 → 启动与游戏检测」开启「随黑夜君临自动启动」，下次登录 Windows 后生效。
5. 使用商店速查前，在游戏中打开商人的商店菜单，在「商店速查」页面绑定「录制商店菜单」快捷键并按下（或点击「5 秒后录制」后切回游戏）。
6. 右键或左键双击悬浮窗，或右键点击系统托盘图标，可通过菜单打开主界面，并切换地图识别与缩圈计时。关闭主界面会隐藏到托盘；完全退出请选择菜单中的「退出程序」。缩圈计时默认同时使用图像和音频检测，可在「设置 → 音频采集」确认是否采集到游戏声音。

悬浮窗只在游戏运行时显示，因此请在游戏运行、主界面打开时拖动调整位置；显示方式、透明度等在通用设置中调整。

**更新检查**：关于页面的更新检查目前仍跟随上游 Release。安装上游版本会失去本分支新增功能；更新本分支请重新构建或从 Actions 获取。用户目录中的设置在不同版本间保留。

### 识别与问题反馈

- 识别异常时，先检查标定区域是否准确、是否被其他窗口遮挡。
- 自动区域跟随 16:9 游戏窗口的位置和尺寸；手动区域在更换显示器、分辨率、缩放或窗口位置后需检查并重新标定。
- 商店速查识别不到或误判时，在「商店速查」页面查看实时匹配度，重新录制或调整「商店菜单匹配阈值」。
- 可从「关于 → 问题反馈」导出诊断 ZIP。本分支新增功能的问题请不要反馈到上游仓库。

## 从源码运行

### 运行环境

- Python 3.11 及以上，主要支持 Windows。
- macOS 仅用于开发调试，联机状态显示模拟数据，无法检测游戏窗口；随游戏启动不可用。
- macOS 截图需要屏幕录制权限；透明悬浮窗显示异常时，可在通用设置中选择“普通窗口”。

### 安装与启动

以下命令均在仓库根目录执行。推荐用 `uv` 按 `uv.lock` 安装依赖：

```bash
uv sync --locked --dev
uv run python main.py
```

也可以使用标准 `venv`。Windows PowerShell：

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e . pytest ruff
.venv\Scripts\python.exe main.py
```

macOS：

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e . pytest ruff
.venv/bin/python main.py
```

安装后，也可在已激活的虚拟环境中运行 `nightreign-overlay-helper` 启动。Windows 源码运行联机状态功能前，需单独构建辅助程序，详见[联机状态文档](docs/features/p2p.md)。

### 验证

```bash
uv run pytest -q
uv run ruff check .
uv run ruff format --check .
```

性能改动可用进程内基准对比（不截屏、不安装键鼠钩子），说明见[测试策略](docs/development/testing/README.md#进程内稳态开销基准)：

```bash
QT_QPA_PLATFORM=offscreen uv run python tools/benchmark_runtime.py --images <截图目录>
```

### Windows 构建

在 Windows x64 上安装 `uv`、.NET 8 SDK 和 Visual Studio 2022 C++ Build Tools（含 Windows SDK），然后运行 `build.bat`。脚本使用 Python 3.13 和锁定依赖生成完整发布文件夹，包含 DirectX 截图检测组件。

构建流程、GitHub Actions ZIP 下载方式及发布验收要求见[发布指南](docs/development/releases/README.md)。

## 项目文档

[文档总索引](docs/INDEX.md)汇总了项目概览、架构、功能、使用指南和开发维护资料：

- 了解项目：[项目概览](docs/overview.md)、[架构文档](docs/architecture/README.md)。
- 查阅功能：[功能文档](docs/features/README.md)、应用内教程；本分支新增见[商店速查](docs/features/shop-guide.md)与[启动与游戏检测](docs/features/game-detection.md)。
- 排查问题：[使用与诊断指南](docs/guides/README.md)。
- 开发与发布：[开发约定](docs/development/contributing.md)、[测试策略](docs/development/testing/README.md)、[Windows 构建与发布](docs/development/releases/README.md)。

## 安全性声明

本工具是独立程序，并非游戏 Mod 或插件。识别功能主要依靠分析游戏截图及音频，不读写游戏进程内存，不修改游戏数据或文件，不注入代码、不改变游戏运行逻辑；读取 Steam P2P 网络包仅用于延迟测量，不截获或修改游戏信息。判断游戏是否运行时只查询窗口标题和进程文件名。「随黑夜君临自动启动」仅在开启时创建一个 Windows 任务计划（`NightreignOverlayHelper Autostart`），关闭该选项即删除。

按目前的工作方式，本工具通常不会触发反作弊检测，可在官方联机模式下正常使用。但任何第三方软件都存在潜在风险，无法保证始终不被反作弊系统判定为异常；请自行评估并承担使用风险。

## 致谢

- [NeuraXmy](https://github.com/NeuraXmy)：上游项目作者。
- [Fuwish](https://github.com/Fuwishx)：地图解包数据支持。
- [雀煊](https://space.bilibili.com/391379672)：大空洞水晶布局分享。
- Steam 社区玩家：深夜模式商店速查表与大空洞金武商店对应表原图（本分支经放大处理后内置）。
- [SteamP2PInfo](https://github.com/tremwil/SteamP2PInfo)：P2P 连接查询与 ETW 延迟测量思路。
- [PyQt-Fluent-Widgets](https://github.com/zhiyiYo/PyQt-Fluent-Widgets/)：Fluent Design 风格界面组件库。

## 许可证

本项目（含本分支修改）采用 [AGPL-3.0-only](LICENSE)，允许依许可证使用、修改和再分发（包括商业使用），不提供任何担保。分发本分支的程序时，请同时提供本仓库对应版本的源码。

第三方组件保留各自许可：SteamP2PInfo 为 MIT，MaaWin32Screencap 为 LGPLv3（含领先上游的修复，见声明），PyQt6-Fluent-Widgets 和 PyQt6 为 GPLv3。完整文本与说明见[第三方声明](src/nightreign_overlay/resources/licenses/THIRD-PARTY-NOTICES.md)及[对应源码获取与构建说明](src/nightreign_overlay/resources/licenses/SOURCE.md)。

Windows 程序包附带 `licenses/`、`third-party/` 和 `SOURCE.md`；`build.bat` 同时生成对应源码 ZIP。分发时保留完整程序文件夹，并提供对应源码下载入口。许可文本也可在「关于 → 许可证与源码」中离线查看。
