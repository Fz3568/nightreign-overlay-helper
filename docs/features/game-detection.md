# 启动与游戏检测

## 文件

- [`src/nightreign_overlay/platforms/autostart.py`](../../src/nightreign_overlay/platforms/autostart.py)
- [`src/nightreign_overlay/core/game_window.py`](../../src/nightreign_overlay/core/game_window.py)
- [`src/nightreign_overlay/ui/quick_toggles.py`](../../src/nightreign_overlay/ui/quick_toggles.py)
- [`src/nightreign_overlay/app.py`](../../src/nightreign_overlay/app.py)

## 随黑夜君临自动启动

通用设置「启动与游戏检测」中的「随黑夜君临自动启动」（`app.launch_with_game`，默认关闭）在已提权的应用内用 `schtasks /Create /XML` 注册任务计划 `NightreignOverlayHelper Autostart`：

- 触发器：当前用户登录后延迟 10 秒；运行级别 `HighestAvailable`，因此开机后以管理员权限启动而不弹出 UAC。
- 动作：打包版运行 `nightreign-overlay-helper.exe --autostart`；源码版优先使用 `pythonw.exe main.py --autostart`。
- 无执行时间限制、使用电池时不停止、已有实例时忽略新实例。
- 每次启动 2 秒后按当前安装路径刷新任务；关闭开关或重置设置时删除任务。注册失败时开关恢复关闭并提示。

`--autostart` 等同于托盘最小化启动；从设置页重启时会去掉该参数，以便重新显示主界面。

## 等待游戏与自动识别

- `GameWindowMonitor` 每 500 ms 检查标题包含 `ELDEN RING NIGHTREIGN` 的顶层窗口，Windows 上还要求其进程为 `nightreign.exe`（无法查询进程时沿用仅标题判断），避免浏览器或 Steam 页面误判。状态变化时发布 `GameWindowChanged(open)`。
- `app.only_while_game_running`（默认开启，设置项「仅在游戏运行时工作」）：游戏窗口不存在时 `ForegroundPolicy.running_allowed` 为假——所有悬浮窗隐藏（透明与普通窗口模式均适用，且没有主界面例外，因此调整悬浮窗位置需在游戏运行时进行），快捷键忽略，截图与识别暂停；首次轮询前视为未知，不做限制。使用远程串流等本机无游戏窗口的方式时可关闭此项。
- 音频采集同样遵守 `running_allowed`：游戏未运行时不启动、不重试辅助程序（进程回环模式原本每秒重启一次等待 `nightreign.exe`，设备模式原本持续分析系统混音），游戏窗口出现后自动开始。
- 游戏启动或关闭时：地图识别清空当前地形并重新进入待识别状态；缩圈计时在游戏关闭时清空倒计时；商店速查清空菜单状态。识别本身无需手动触发。
- `app.notify_game_detected`（默认开启）：游戏启动／关闭时显示托盘通知。

## 快捷开关

`QuickToggles` 为地图识别（`map_detect`，种子识别）与缩圈计时（`day_timer`）提供统一入口：

- 缩圈计时：状态即插件启用状态，关闭即停用插件。
- 地图识别：通过 `MapOverlayToggleApi` 只显示／隐藏地图信息悬浮窗（持久化为 `plugins.map_detect.show_overlay`），后台识别与 `MapTerrainChanged` 照常工作，商店速查的大空洞判断不受影响；插件被首页开关完全停用时，打开快捷开关会重新启用插件。

入口：

- 托盘菜单与所有悬浮窗右键菜单中的可勾选项（`OverlayManager.menu_extensions`）。
- 全局快捷键 `app.toggle.map_detect`、`app.toggle.day_timer`，默认未绑定，在通用设置「快捷开关」中设置；回调延迟到下一轮事件循环执行，避免在快捷键分发中注销插件自身的快捷键。
- 通用设置「快捷开关」中的开关（`QuickToggleSwitch`），与托盘、右键菜单语义相同。
- 首页插件开关仍表示完全启用／停用插件。

悬浮窗右键菜单在关闭后立即 `deleteLater()`，不再作为悬浮窗子对象累积；否则悬浮窗被释放时连带销毁这些菜单会使 qfluentwidgets 的样式表登记回调访问已销毁对象而崩溃。

## 验证

`tests/platforms/test_autostart.py`、`tests/core/test_game_detection.py`、`tests/ui/test_quick_toggles.py` 覆盖任务定义、注册失败、检测门控、进程过滤与各入口同步。登录自启与实际游戏启动需实机验收。

[返回功能索引](README.md)
