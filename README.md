# ST2DriveIcon · ST2 の 磁盘个性化定制Tool

[![Version](https://img.shields.io/badge/version-2.15.2-4c8dff.svg)](#更新日志)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-0a7cd6.svg)](#系统要求)
[![Python](https://img.shields.io/badge/python-3.9%2B-3776ab.svg)](https://www.python.org/)
[![UI](https://img.shields.io/badge/UI-PySide6%20%7C%20PyQt6%20fallback-41cd52.svg)](https://doc.qt.io/qtforpython/)
[![License](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Tests](https://img.shields.io/badge/tests-529%20passed-brightgreen.svg)](#测试与构建)

> 给磁盘和 U 盘换一个好看的图标，插到任何电脑都能立刻显示。单文件绿色便携，U 盘即插即用。

一个纯原创实现的 Windows 桌面工具：选图 → 裁剪 → 调形状 / 描边 / 阴影 → 一键写入。不依赖任何第三方封装库，所有 Win32 调用均通过 `ctypes` 直接对接系统 DLL。

---

## 目录

- [核心亮点](#核心亮点)
- [界面预览](#界面预览)
- [快速上手（普通用户）](#快速上手普通用户)
- [系统要求](#系统要求)
- [开发者指南](#开发者指南)
- [项目结构](#项目结构)
- [技术细节](#技术细节)
- [测试与构建](#测试与构建)
- [常见问题](#常见问题)
- [更新日志](#更新日志)
- [作者与许可](#作者与许可)

---

## 核心亮点

### 跨电脑不留缓存

图标文件按内容指纹命名 `drive_icon_<hash8>.ico`。内容一变，文件名就变，Windows 无法再命中旧文件名缓存 —— U 盘在 A 电脑换过图，插到 B 电脑也是新图标，不需要手动重建图标缓存。

- 自动解析 `autorun.inf` 的 `Icon=` 声明，兼容旧版 `drive_icon.ico` / `.drive_icon.ico`
- 新指纹提交成功后才清理旧图标；中途失败时旧图标与原 `autorun.inf` 完整保留
- 恢复默认时清理全部历史命名，不影响第三方图标文件

### PSD 式「继续修改」

每次成功应用后，自动为该磁盘保存一份工程快照：

```text
DriveIconStudio_projects/serial_<卷序列号>/
├─ source.png      # 无损原图
└─ project.json    # 裁剪、缩放、平移、形状、描边、阴影、注册表开关
```

点「继续修改」即可完整恢复上次的原图、裁剪框与全部风格参数，随时回来接着微调。工程按卷序列号保存，U 盘换电脑、换盘符（E: → G:）都不会读错旧工程。

### 真·单文件 U 盘绿色便携

只需要一个 `ST2DriveIcon.exe`。所有运行期数据都在 EXE 同级目录：

| 文件 | 用途 |
|---|---|
| `DriveIconStudio.ini` | 窗口位置、主题、上次导出目录 |
| `DriveIconStudio_presets.json` | 自定义风格预设 |
| `DriveIconStudio_projects/` | 工程快照 |
| `DriveIconStudio.log` | 运行日志 |

盘符变化也不影响读取（路径始终基于 `sys.executable`）。不写 HKCU 个人配置项，不依赖安装程序。

> 数据文件名沿用 `DriveIconStudio*` 前缀，用于兼容旧版本 U 盘里已有的预设与工程，升级后不会丢失。

### 高危盘安全护栏

自动识别并分级保护，避免误伤系统与启动分区：

- **系统盘**：红色胶囊标记，写入前二次确认
- **PE / 引导盘**：橙色胶囊标记，合并为一次清晰确认
- **只读 / 写保护盘**：直接拒绝写入并说明原因
- 多选应用或恢复时，高危盘的风险详情合并到一次确认，默认焦点在「取消」

### 专业级图标管线

- 4× 超采样抗锯齿蒙版，形状外 Alpha 严格为 0
- 无偏色描边，沿形状外轮廓等宽绘制
- PS 风格投影（方位 / 距离 / 透明度 / 模糊）
- 一次直出 16 / 24 / 32 / 48 / 64 / 128 / 256 七层高清 ICO
- 直接从原图裁剪区域生成每一层，不做「先缩到 512」的二次模糊

### 顺手交互

- `Alt + 滚轮` 按鼠标位置缩放画布（兼容 Windows 水平滚轮增量）
- 右键拖动平移长图，方向键 1px 微调（`Shift` 10px）
- `Ctrl + V` 贴剪贴板图片；输入框内不抢按键
- 管理员模式下通过 `WM_DROPFILES` 绕过 UIPI，资源管理器拖图直接可用
- 全屏跨屏吸管，多显示器混合 DPI 按各自屏幕坐标取色
- 深浅主题跟随系统，Win11 DWM 标题栏与软件主题一体（激活 / 失焦一致）
- 风格预设、多选批量应用与恢复、清单式应用 / 恢复汇总

---

## 界面预览

### 主界面

左侧磁盘卡片显示缩略图、卷标、类型与状态胶囊、空间占用条；中间是裁剪画布；右侧是预设与风格参数。

![主界面](docs/screenshots/main.png)

### 编辑页面

拖动裁剪框定位，`Alt + 滚轮` 缩放，右侧实时调整形状、描边与阴影。

![编辑页面](docs/screenshots/editor.png)

### 实际效果

应用后资源管理器中的磁盘图标（上方为「此电脑」视图）。

![实际效果](docs/screenshots/effects.png)

> `review_screenshots/` 为历史版本的开发验收图，仅作存档，不代表当前 UI。

---

## 快速上手（普通用户）

1. 打开右侧 **Releases** 页面，下载最新的 `ST2DriveIcon.exe`
2. 把 EXE 放到 U 盘根目录（或任意文件夹），双击运行
3. 弹出 UAC 时选择「是」—— 写本地磁盘注册表、通知资源管理器刷新图标需要管理员权限
4. 左侧选择目标磁盘 → 选择图片 → 拖动裁剪 → 选形状 / 描边 / 阴影 → 点「确定并应用图标」

**U 盘便携用法**：EXE、`DriveIconStudio.ini`、`DriveIconStudio_presets.json`、`DriveIconStudio_projects/` 放在同一个文件夹即可。U 盘换电脑、换盘符都不影响预设和工程读取。

**恢复默认**：点「恢复默认图标」，会清理本工具生成的图标文件、`autorun.inf` 与注册表项；盘上原有的第三方 `autorun.inf` 会自动还原。

**安全退出 U 盘**：写入完成后，请在系统托盘「安全弹出硬件」后再拔盘，避免写入缓存未落盘。

> **杀毒软件提示**：EXE 由 PyInstaller `--onefile` 打包，部分杀软可能对自解压启动器误报。如遇拦截，请添加信任或从源码自行构建。

---

## 系统要求

- Windows 10 / Windows 11（x64）
- 从 Release 运行：无需安装 Python
- 从源码运行：Python 3.9+、`PySide6`、`Pillow`

```bash
pip install PySide6 Pillow
```

不需要 `pywin32`。所有 Win32 调用（`SetFileAttributesW`、`SHChangeNotify`、`GetVolumeInformationW`、`DwmSetWindowAttribute` 等）均使用 `ctypes` 并显式声明 `argtypes` / `restype`。

---

## 开发者指南

### 源码运行

```bash
python src\main.py
```

### 无头测试

```bash
set QT_QPA_PLATFORM=offscreen
python src\smoke_test.py        # 172 项主路径验收
python src\regression_test.py   # 357 项回归测试
python -m pytest -q             # 统一入口（子进程串联两套脚本）
```

合计 529 项断言全部通过。测试不会写入真实 `C:`、`F:` 或真实 `HKLM` 注册表：所有盘符使用临时目录 / 假盘符，注册表与 Shell 刷新均打桩。

### 一键打包

```bash
pip install pyinstaller pytest
python build.py
```

`build.py` 会自动完成：

1. `constants.py` 与 `version_info.txt` 版本一致性校验
2. 入口、图标、资源文件完整性检查
3. `smoke_test.py` + `regression_test.py` + `pytest` 测试门禁
4. PyInstaller `--onefile --windowed --uac-admin` 打包
5. EXE 版本资源、大小、SHA-256 验收
6. 清理 `build/`、`dist/`、`.spec` 与测试缓存

产物复制到项目根目录 `ST2DriveIcon.exe`。

> PyInstaller `--onefile` 启动器会有一个父进程和一个实际应用子进程，任务管理器中看到两个 `ST2DriveIcon.exe` 属正常现象。

---

## 项目结构

```text
ST2DriveIcon/
├─ src/
│  ├─ main.py                     # 薄入口：日志、QApplication、MainWindow
│  ├─ driveicon/
│  │  ├─ constants.py             # 版本、作者、路径、文件名常量
│  │  ├─ models.py                # DriveEntry / NormalizedCrop / RenderStyle
│  │  ├─ policy.py                # 高危盘识别与写入策略
│  │  ├─ imaging.py               # 4x 超采样蒙版、描边、阴影、7 层 ICO
│  │  ├─ win32_api.py             # 纯 ctypes Win32 / Shell / DWM / UIPI
│  │  ├─ writer.py                # 两阶段事务写入、Undo Log、恢复、导出
│  │  ├─ session.py               # 多盘草稿与选中集合
│  │  ├─ presets.py               # 风格预设持久化
│  │  ├─ projects.py              # 工程快照（source.png + project.json）
│  │  ├─ qt_compat.py             # PySide6 优先 / PyQt6 回退
│  │  └─ ui/
│  │     ├─ main_window.py        # 主窗口编排、异步 I/O、热插拔
│  │     ├─ cropper.py            # 裁剪画布、Alt+滚轮、平移
│  │     ├─ widgets.py            # 磁盘卡片 delegate、预览框
│  │     ├─ theme.py              # 深浅主题与 QSS
│  │     ├─ dialogs.py            # 主题化消息 / 输入框
│  │     ├─ export_dialog.py      # 导出目录选择
│  │     └─ color_picker.py       # HSV 取色器 + 跨屏吸管
│  ├─ smoke_test.py               # 无头冒烟验收
│  ├─ regression_test.py          # 回归测试
│  └─ version_info.txt            # Windows EXE 版本资源
├─ tests/test_all.py              # pytest 统一入口
├─ build.py                       # 一键构建流水线
└─ PROJECT_HANDOFF.md             # 架构 / 交接文档
```

分层约束：

- `writer.py` / `imaging.py` / `projects.py` 不依赖 Qt 控件，可安全运行在后台线程
- Worker 线程只使用 `PIL.Image` / `QImage`，绝不触碰 `QPixmap`、控件或弹窗
- 所有磁盘策略检查与高危确认都在主线程完成

---

## 技术细节

| 能力 | 实现 |
|---|---|
| 图标写入 | `autorun.inf`（U 盘跨机）+ `HKLM\...\DriveIcons\<盘符>\DefaultIcon`（本地盘） |
| 防缓存 | `drive_icon_<sha256[:8]>.ico` + `Icon=<文件名>,0` |
| 原子性 | 先写盘内临时文件，再 `os.replace`；失败按 Undo Log 逆序还原 |
| 图标刷新 | `SHChangeNotify` + `ie4uinit -show` |
| 渲染 | Pillow 4× 超采样蒙版，逐尺寸 LANCZOS 缩放 |
| 主题标题栏 | `DwmSetWindowAttribute` 20 / 19、35、36、34 |
| 多屏取色 | 逐屏 `grabWindow(0)` + 逻辑几何合成，混合 DPI 安全 |
| 本地存储 | EXE 同级目录，`QSettings.IniFormat`，不写 HKCU |

---

## 测试与构建

| 套件 | 数量 | 覆盖范围 |
|---|---:|---|
| `smoke_test.py` | **172** | 主路径、Alpha、7 层 ICO、autorun、预览、交互、阴影、主题 |
| `regression_test.py` | **357** | 事务、线程生命周期、热插拔、策略、工程快照、多屏、DWM、预设联动 |
| `pytest` | 2 | 子进程串联两套脚本并断言 0 failed |

当前版本构建产物：

```text
版本:      2.15.2
大小:      55,181,771 字节
SHA-256:   700278B8E5C4DBB933D4FA57B469F0972B2433FD9611011B4DF74C3830C1A8E0
```

> 每次发版请以 Release 页面标注的大小与 SHA-256 为准。

---

## 常见问题

**Q：应用后资源管理器还是旧图标？**
A：先按 `F5`；仍不刷新时重新打开资源管理器窗口。本工具已调用 `SHChangeNotify` + `ie4uinit`，跨电脑场景由内容指纹命名兜底。

**Q：为什么需要管理员权限？**
A：写本地磁盘的 `HKLM\...\DriveIcons` 注册表项、修改卷标、通知 Shell 刷新都需要管理员权限。U 盘只写 `autorun.inf`，但统一以管理员启动可避免反复提权。

**Q：会把文件写进我的磁盘根目录吗？**
A：只写 `drive_icon_<hash8>.ico` 与 `autorun.inf`（均为隐藏 + 系统属性）。工程快照只存在软件数据目录，绝不写入目标磁盘根目录。

**Q：卸载后图标还在吗？**
A：图标信息写在磁盘内部（`autorun.inf` + ico），删软件不会自动消失；请先用「恢复默认图标」清理，再删除 EXE。

**Q：预设和工程会跟着 U 盘走吗？**
A：会。它们保存在 EXE 同级目录，随 U 盘一起携带；盘符变化不影响读取。

---

## 更新日志

### v2.15.2

- **修复**：部分 Windows 11 24H2 机器上，本地固定盘（如 C:、D:）应用图标后资源管理器仍显示系统默认盘图标，F5、`ie4uinit`、重启资源管理器均无效。根因是该系统版本对本地盘的**新图标文件名**会缓存一次解析失败，之后不再重读。
- **变更**：本地固定盘改用稳定的 `drive_icon.ico`（每次覆盖同一路径）；可移动 U 盘继续使用内容指纹 `drive_icon_<hash8>.ico`，跨电脑防缓存能力不受影响。
- **兼容**：旧版留下的 `drive_icon_<hash8>.ico` 在下次应用时自动清理；读取逻辑仍同时兼容指纹名与 `drive_icon.ico` / `.drive_icon.ico`。
- **测试**：`smoke_test.py` 172 项；`regression_test.py` 361 项；pytest 2 项。

### v2.15.1

- **修复**：同一块 U 盘换电脑换盘符后，「继续修改」可能命中旧盘符的旧工程。工程目录按卷序列号归一（`serial_<serial>`），写入后自动清理同序列号的冗余目录，读取时按 `saved_at` 取最新一份。
- **修复**：多屏吸管放大镜画面错位。`paintEvent()` 复用当前屏幕的几何与截图计算切片，不再按总虚拟宽缩放。
- **修复**：预设 `（当前已微调）` 漏同步 —— 单独拖动描边粗细滑块也会触发；点「继续修改」恢复工程后重新匹配预设。
- **修复**：高分屏（125% / 150%）下管理员模式拖放 `WM_DROPFILES` 坐标按 `devicePixelRatioF()` 换算为逻辑坐标。
- **修复**：换电脑后 `.ini` 中的失效导出目录自动回退桌面 / 家目录。
- **修复**：左栏 `有工程` 胶囊移到第一行，第二行优先保证 `NTFS · 151.0 GB` 完整显示；胶囊过多时先隐藏次要胶囊，绝不截断容量文本。
- **修复**：`IconWriter._undo()` 在本轮新建注册表键而原本无旧值时，也会删除该键。
- **修复**：`save_project()` 临时文件 `finally` 清理；删除重复的 `keyPressEvent` 死方法。

### v2.15.0

- **左栏卡片化**：64px 卡片，32×32 缩略图、加粗标题、类型 / 状态彩色胶囊、行底 3px 占用条（85% / 95% 阈值变色）。
- **标题栏接管**：`ctypes` DWM 封装（20 / 19、35、36、34），激活 / 失焦、深色 / 浅色与软件主题一致。
- **后台工程快照**：`source.png` 与 `project.json` 改由后台线程保存，大图应用收尾不卡顿。
- **跨屏吸管**：按各屏逻辑几何合成虚拟桌面截图，兼容多屏不同 DPI。
- **多选恢复默认**：只读盘拒绝并汇总原因，高危盘合并为一次确认。
- **多选贴图提示**：多选时窗口拖放或 `Ctrl+V` 仅挂到焦点盘，状态栏明确提示。
- **预设微调联动**：参数不再匹配预设时显示只读的 `（当前已微调）`。
- **日志句柄**：退出时 `logging.shutdown()` 释放日志文件。

### v2.14.0

- **跨电脑防缓存**：图标改为内容指纹命名 `drive_icon_<hash8>.ico`，彻底解决旧电脑命中本地图标缓存不刷新的问题。
- **统一探测**：`find_drive_icon_file()` 优先 autorun 声明，其次最新指纹，最后旧版命名。
- **兼容旧盘**：旧版 `drive_icon.ico` / `.drive_icon.ico` 可识别、预览、导出、替换与恢复清理。
- **事务安全**：新指纹提交成功后才清理旧图标；失败时旧图标与原 `autorun.inf` 完整保留。

### v2.13.0

- 每块磁盘独立保存图片 / 裁剪；多选应用时各盘各写各的，风格参数同步。
- 图片可直接拖到左侧某一行，只挂到该盘并选中，不自动写盘。
- 预设两行布局、三行分组提示栏、作者署名更新与页脚美化。
- PSD 式「继续修改」工程快照上线。

### v2.12.0

- 移除旧「圆角预设 / 刷新图标缓存 / 批量应用 / 回滚图标」按钮，改为 Ctrl / Shift 多选后一次应用。
- 导出改为「导出图片文件」：文件夹内 `icon.ico` + 16~256 七张 PNG。
- 修复导出按钮未接线、应用按钮不可见、热插拔串盘、裁剪框漂移、透明 PNG 蒙版覆盖等一批问题。
- 图标 / autorun 改为临时文件 + `os.replace` 原子替换。
- 主题选择持久化并跟随系统变化，增加运行日志。

### v2.11.0

- 修复开启阴影后图标被挤小 21%：阴影不再占位，图标始终填满画布。
- Qt 取色器全中文（内嵌 `qtbase_zh_CN.qm`），主题下拉框换自绘 chevron。
- 导出同时生成七尺寸 PNG 套装；新增圆角预设与回滚 / 批量应用（后续版本移除）。

### v2.10.0 及更早

- v2.10.0：小尺寸不再画阴影、描边支持透明度、状态栏署名与 BiliBili 按钮。
- v2.9.x：预览态禁用编辑控件、阴影留白固定比例、磁盘详情与占用条。
- v2.8.0：阴影四项可调、修饰键缩放、锁定 1:1 移入工具栏。
- v2.7.0：深浅 / 跟随系统三档主题、描边、取消编辑、PS 风格快捷键。
- v2.6.0：修改卷标并同步 `Label=`，EXE 默认管理员启动。
- v2.5.0：`QIcon.pixmap(256)` 修复图标预览模糊，每盘独立裁剪态。
- v2.4.0：磁盘图标预览 / 裁剪双态、专属 `app.ico`。
- v2.3.0：图标改为 `drive_icon.ico`，修复前导点命名不被 autorun 识别。
- v2.2.0：导出独立 `.ico`、盘符图标状态检测。
- v2.1.0 / v2.0.0 / v1.0.0：MIT 许可与版本资源、三种形状与 4× 超采样蒙版、首个可用版本。

---

## 作者与许可

- **作者**：ST2ange | 基米奈 大肥鱼
- **BiliBili**：<https://space.bilibili.com/3494364054198380>
- **许可**：[MIT License](LICENSE)

```text
Copyright (c) 2026 ST2ange | 基米奈 大肥鱼
```

如果这个工具帮到了你，欢迎在 BiliBili 关注或在 GitHub 点一个 Star。

---

## 免责声明

本工具只修改磁盘图标的显示配置，不触碰磁盘数据、不格式化、不修改引导记录。使用前仍建议对重要数据做好备份。因误操作导致的任何损失，作者不承担责任。





