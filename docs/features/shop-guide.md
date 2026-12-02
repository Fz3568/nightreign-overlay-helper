# 商店速查

## 文件

- [`src/nightreign_overlay/plugins/shop_guide/plugin.py`](../../src/nightreign_overlay/plugins/shop_guide/plugin.py)
- [`src/nightreign_overlay/plugins/shop_guide/detector.py`](../../src/nightreign_overlay/plugins/shop_guide/detector.py)
- [`src/nightreign_overlay/plugins/shop_guide/overlay.py`](../../src/nightreign_overlay/plugins/shop_guide/overlay.py)
- [`src/nightreign_overlay/plugins/shop_guide/config.py`](../../src/nightreign_overlay/plugins/shop_guide/config.py)
- 图片：`src/nightreign_overlay/plugins/shop_guide/images/`

## 职责

商人的商店菜单打开时显示两张速查表，菜单关闭后隐藏：

| 速查表 | 图片 | 显示条件 |
| --- | --- | --- |
| 深夜模式商店速查 | `deep_night_shop.jpg` | 商店菜单打开（所有地图） |
| 大空洞金武商店对应武器 | `great_hollow_gold_shop.png` | 商店菜单打开，且地图识别确认当前地形为大空洞 |

两张图由社区原图（Steam 创意工坊）经去 JPEG 块噪、Lanczos 放大（2× / 3×）和锐化得到，未使用 AI 超分。替换时保持文件名即可。

## 依赖

`requires=("capture", "input", "region")`, `optional=("map_detect",)`

大空洞判断只来自 `map_detect` 的公开契约：`MapRecognitionApi.earth_shifting()` 与事件 `MapTerrainChanged(earth_shifting)`（`GREAT_HOLLOW = 4`）。地图识别插件被停用、尚未识别、DAY I 新一局开始或游戏关闭时为 `None`，大空洞速查表不显示。只隐藏地图信息悬浮窗（快捷开关或「显示地图信息悬浮窗」设置）不影响识别；识别仍需在每局打开一次完整地图。

## 商店菜单识别

1. 区域 `shop_guide.header_region`：默认取 2560×1440 参考布局的 `(52, 28, 400, 118)`，即左上角菜单图标框与标题；可手动标定。
2. 模板：用户在商店菜单打开时录制一次（快捷键 `shop_guide.record_template`，或设置页按钮倒计时 5 秒后录制）。原始截图保存为用户数据目录下的 `shop_guide/shop_menu_header.png`。
3. 每帧把当前区域缩放到模板尺寸，转灰度并高斯模糊后计算归一化相关系数；无纹理画面（黑屏）得 0。
4. `ShopMenuState` 防抖：连续 2 帧达到阈值（默认 80%）视为打开，连续 3 帧低于阈值视为关闭。

由于模板来自用户自己的游戏，识别不依赖游戏语言与分辨率；修改游戏语言或 HUD 后需重新录制。手动标定区域成功后立即重新录制。

## 快捷键

| action_id | 默认绑定 | 行为 |
|-----------|---------|------|
| `shop_guide.record_template` | 未绑定 | 以当前标题区域录制商店菜单模板 |
| `shop_guide.toggle` | 未绑定 | 手动显示／隐藏速查表（大空洞表仍需识别为大空洞） |
| `shop_guide.calibrate_region` | 未绑定 | 手动框选标题区域并重新录制 |

## 必须保持的约束

- 大空洞速查表只由 `MapTerrainChanged` / `MapRecognitionApi` 决定，不自行推断地图。
- `GameWindowChanged` 到来时清空菜单状态与手动显示；游戏关闭时清空大空洞状态。
- 速查表悬浮窗使用 `show_overlay()` / `hide_overlay()`，遵守全局前台门控；「预览位置」同时显示两张表供拖动。
- 重置设置清除标题区域与快捷键，不删除已录制模板。

## 验证

`tests/plugins/test_shop_guide.py` 覆盖模板相关度、缩放一致性、防抖、录制失败、阈值、开关、手动显示与大空洞门控；`tests/plugins/map_detect/test_map_detect.py` 覆盖地形事件的发布与重置。真实游戏中的菜单识别率需实机验收。

[返回功能索引](README.md)
