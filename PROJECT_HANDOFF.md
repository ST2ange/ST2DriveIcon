# DriveIcon Studio · 项目交底 / Architecture Handoff

> 面向对象：接手架构设计、代码指导或继续开发的 AI / 工程师。
> 目的：不依赖本机文件，也能快速理解项目目标、当前实现、数据流、约束、风险和可演进方向。
> 版本：**2.13.0**（2026-12-05）
> 源码事实优先级：`src/main.py` > 本文件 > `README.md` / `BUG_REPORT.md`。历史 BUG 条目可能保留修复前的旧行号和旧测试数，以“当前实现”章节为准。

---

## 0. 先读这 10 条

1. **这是一个 Windows 桌面工具**：给磁盘 / U 盘换图标、改卷标、导出 ICO/PNG，并恢复默认图标。
2. **不是分区、引导或数据工具**：只改盘根目录的 `drive_icon.ico` / `autorun.inf` 和注册表 `DriveIcons`，不格式化、不碰引导记录。
3. **主实现是单文件**：`src/main.py`，约 4.2k 行；PySide6 优先，PyQt6 作为回退。
4. **Windows 机制**：可移动盘用 `autorun.inf`，本地固定盘用 `HKLM\...\Explorer\DriveIcons\<盘符>\DefaultIcon`；两者都写时以 autorun 为跨机方案、注册表为本地兜底。
5. **当前版本 2.13.0**：多盘独立图片/裁剪、行级拖图、实时颜色选择器、方向键微调已加入。
6. **当前测试基线**：`smoke_test.py` 167/167，`regression_test.py` 67/67；测试是自写 `check()`，不是 pytest。
7. **没有 git 仓库**：项目目录只有源码和交付物，没有 `.git`；不要把“未提交”当成状态。
8. **一个重要的产品红线**：用户真实机器上 `F:` 是 PE 启动分区，曾经要求开发/测试绝不写 F:。**当前代码本身没有针对 F:/系统盘的硬保护**，只在测试流程里避免。
9. **用户已明确的产品决策**：不恢复圆角预设、刷新缓存按钮、批量应用按钮、回滚按钮；拖图到磁盘行只挂图不自动写盘；颜色透明度用 A 通道长条；方向键 1px；多选时形状/描边/阴影/颜色同步。
10. **当前最大架构风险**：单文件 + UI 线程同步渲染/写盘 + 没有强制的系统盘/PE 盘保护 + 没有完整的写入事务/撤销机制。

---

## 1. 项目是什么

### 1.1 一句话

**DriveIcon Studio（ST2 の 磁盘个性化定制Tool）** 是一个 Windows 桌面应用：扫描本机磁盘，导入图片，裁剪成图标，生成 16/24/32/48/64/128/256 七层 ICO，写入 U 盘 `autorun.inf` 或本地盘注册表，让资源管理器显示自定义盘符图标。

### 1.2 目标用户与使用场景

- 想给 U 盘、移动硬盘、本地数据盘换图标的人。
- 想把图标导出成 ICO/PNG 套装，给文件夹、快捷方式、网页 favicon 用的人。
- 需要同时处理多块盘、每块盘用不同图片的人。
- 需要修改卷标（磁盘名称）并让名称跨电脑保留的人。
- 当前作者：**ST2ange | 大肥鱼**；许可证 MIT。

### 1.3 明确的非目标

- 不修改磁盘数据、分区表、引导记录、文件系统。
- 不做驱动安装、系统美化、资源管理器替换。
- 不保证在企业策略禁用 AutoRun 的环境里 U 盘图标仍生效。
- 不是跨平台软件；Linux/macOS 无对应机制。

---

## 2. 当前交付状态

| 项目 | 状态 |
|---|---|
| 版本 | **2.13.0** |
| 主程序 | `src/main.py`，约 4.2k 行 |
| 发布 exe | `DriveIconStudio.exe`，**55,053,664 B** |
| exe VersionInfo | FileVersion/ProductVersion = **2.13.0** |
| exe SHA-256 | `25A2E618DD4217E85F9E3FD73BE2112FF0E21C27C764D8C53E2812C4A34F91DA` |
| EXE 形态 | PyInstaller `--onefile --windowed --uac-admin`，manifest 要求管理员 |
| 源码 SHA-256 | `main.py` `6A40993567853C67F066918A2991DAAE5B74579A7BD0EEEBD8F8F12FFD183A27`；`smoke_test.py` `C49B9D02E4B5C775C36C7DADEF06A44B85FD41257EDB5B88353B6937EFB0C1B9`；`regression_test.py` `703428BBB28CECC19C9C76A750D2B0CFFA2936DD158EF2016676BDF3C2A16842` |
| 测试 | smoke 167/167；regression 67/67；PyQt6 回退探针通过 |
| 运行环境（当前机器） | Python 3.12.10；PySide6 6.12.1；Pillow 13.0.0；PyInstaller 6.22.3 |
| 代码管理 | **没有 git 仓库**；`.gitignore` 存在但目录未初始化 git |

> 版本号出现在 `main.py` 文件头、`__version__`、`src/version_info.txt`、README 更新日志、使用说明、窗口标题。改版本时要同步这些位置。

---

## 3. 目录与文件

```text
D:\DriveIconStudio\
├─ src\
│  ├─ main.py                 # 全部应用代码（约 4.2k 行，单文件）
│  ├─ smoke_test.py           # 原验收测试，167 项 check
│  ├─ regression_test.py      # 修复/新功能回归，67 项 check
│  ├─ make_icon.py            # 生成 app.ico（应用图标，可选构建步骤）
│  ├─ app.ico                 # 应用图标，打包时必须 add-data
│  ├─ check.png               # QCheckBox 勾选对勾，打包时必须 add-data
│  └─ version_info.txt        # Windows 版本资源，2.13.0
├─ review_screenshots\        # 真实字体/修复前后/颜色选择器/Shell 对比截图
├─ BUG_REPORT.md              # 55+ 条缺陷、实测数据、修复记录、已知限制
├─ README.md                  # 对外说明/构建/更新日志
├─ 使用说明.txt                # 面向最终用户的操作说明
├─ DriveIconStudio.exe        # 当前发布产物
├─ LICENSE                    # MIT
└─ PROJECT_HANDOFF.md         # 本文件
```

### 3.1 必须随包携带的资源

- `app.ico`：窗口/任务栏/EXE 图标；`resource_path()` 兼容源码和 `_MEIPASS`。
- `check.png`：QSS `QCheckBox::indicator:checked` 的白色对勾图片。**漏打包会让勾选指示器只显示蓝底、看不到对勾**。
- `qtbase_zh_CN.qm`：Qt 中文翻译。当前取色器已改成自定义对话框，但 Qt 自带对话框/控件仍可能需要。

---

## 4. 运行环境、构建与启动

### 4.1 源码运行

```powershell
cd D:\DriveIconStudio
python src\main.py
```

依赖：

```text
Python 3.9+
PySide6
Pillow
```

不需要 `pywin32`：Win32 API 全部用 `ctypes` 直接调用 `kernel32` / `shell32` / `user32`。

### 4.2 测试运行

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
python src\smoke_test.py
python src\regression_test.py
```

- smoke 当前 **167 passed / 0 failed**。
- regression 当前 **67 passed / 0 failed**。
- regression 会把结果写到 `%TEMP%\driveicon_regression_results.json`。
- 测试默认使用临时目录和假盘符；但仍建议保持管理员环境下对 `_write_registry` / `refresh_shell` 打桩，避免污染真实注册表。

### 4.3 PyInstaller 构建命令

```powershell
pyinstaller --noconfirm --onefile --windowed ^
  --name DriveIconStudio ^
  --icon src\app.ico ^
  --uac-admin ^
  --version-file src\version_info.txt ^
  --add-data "src\app.ico;." ^
  --add-data "src\check.png;." ^
  --exclude-module tkinter ^
  --exclude-module PyQt5 ^
  --exclude-module PyQt6 ^
  src\main.py
```

产物是单文件 exe，`Subsystem=2`（无控制台窗口），启动请求管理员权限。

> 注意：`--onefile` 的 PyInstaller 启动器会有一个父进程和一个实际应用子进程。任务管理器里看到两个 `DriveIconStudio.exe` 是正常现象；清理测试实例最好按进程树或全部同名进程结束。

### 4.4 启动链路

```text
setup_logging()
  -> %LOCALAPPDATA%\DriveIconStudio\app.log
  -> sys.excepthook 弹错误框并写日志
QApplication(...)
  -> AA_DontCreateNativeWidgetSiblings
  -> install_chinese_translations()
  -> app_icon()
MainWindow()
  -> detect_dark_mode()
  -> QSettings("ST2ange", "DriveIconStudio")
  -> _build_ui()
  -> _load_settings()
  -> _connect_system_theme()
  -> _refresh_drives()
app.exec()
```

---

## 5. 架构总览

### 5.1 组件关系

```text
                        ┌─────────────────────────────┐
                        │        MainWindow           │
                        │  QMainWindow / 全局状态      │
                        └───────┬───────────┬─────────┘
                                │           │
          ┌─────────────────────┘           └──────────────────────┐
          │                                                        │
┌─────────▼─────────┐   ┌───────────────┐   ┌─────────────────────▼─┐
│ DriveListWidget   │   │ ImageCropper  │   │ ColorPickerDialog     │
│ + DriveRowDelegate│   │ 裁剪/缩放/形状 │   │ ├ ColorSquare         │
└─────────┬─────────┘   └───────┬───────┘   │ └ ScreenColorPicker   │
          │                     │           └───────────┬───────────┘
          │                     │                       │
          └─────────────┬───────┴───────────────┬───────┘
                        │                       │
              ┌─────────▼─────────┐   ┌─────────▼──────────┐
              │ Win32 / Shell     │   │ PIL / ICO pipeline │
              │ ctypes + winreg   │   │ mask/compose/ICO   │
              └─────────┬─────────┘   └─────────┬──────────┘
                        │                       │
              ┌─────────▼───────────────────────▼─────────┐
              │ 磁盘根目录 / 注册表 / Shell 图标缓存        │
              └─────────────────────────────────────────────┘
```

### 5.2 设计现状（不是理想架构，是当前事实）

- **单文件 monolith**：所有类、函数、Win32 封装、图像算法、UI 都在 `main.py`。
- **无 MVC / ViewModel**：`MainWindow` 同时持有驱动器列表、当前盘、裁剪状态、全局样式、预览定时器、写盘逻辑。
- **无服务层边界**：Win32、PIL、文件写入、UI 弹窗交织在 `MainWindow` 方法里。
- **无后台线程**：所有预览合成、ICO 生成、写盘、Shell 刷新都在 UI 线程执行。
- **无持久化会话**：只持久化主题和窗口几何；图片/裁剪只在内存，关闭即丢失。
- **无 git / CI / 自动构建脚本**：构建命令靠 README 和人工执行。

这些不是“必须马上重写”的理由，但它们是架构 AI 最需要先看到的边界。

---

## 6. 核心数据模型与内存状态

### 6.1 `DriveEntry`

```python
@dataclass
class DriveEntry:
    letter: str       # 'E'
    root: str         # 'E:\\'
    drive_type: int   # 2=REMOVABLE, 3=FIXED, ...
    label: str
    fs: str
    free: int
    total: int
    serial: str = ""  # GetVolumeInformationW 的卷序列号，十六进制字符串

    @property
    def identity(self) -> str:
        return f"{self.letter}:{self.serial or self.root}"
```

要点：

- `identity` 用于区分“同一盘符换了设备”，避免热插拔后把 A 盘的裁剪/图标写到 B 盘。
- 序列号不可用时回退到根路径；`_entry_identity_ok` 在序列号为空时直接返回 True（无法判断）。
- `scan_drives()` 过滤：
  - `GetDriveTypeW` 为 0、光驱、网络盘跳过；
  - 可移动盘根路径不存在 / 总容量为 0 跳过（无介质读卡器）；
  - 可移动盘排在前面，再按盘符排序。

### 6.2 MainWindow 内存状态

| 字段 | 含义 |
|---|---|
| `_drives: list[DriveEntry]` | 最近一次扫描结果 |
| `_current: DriveEntry \| None` | 当前选中的盘（多选时是最后点击/当前行） |
| `_crop_states: dict[str, dict]` | 按 `DriveEntry.identity` 保存的未保存裁剪态 |
| `_stroke_color: QColor` | 全局描边颜色（包含 A 通道） |
| `_preview_timer: QTimer` | 30ms 合并预览刷新 |
| `theme`, `theme_mode`, `dark` | 主题三态/当前调色板 |
| `QSettings` | `theme_mode`、窗口 `geometry` |
| `_shadow_sliders`, `_stroke_widgets`, `_shadow_widgets` | 控件启用/隐藏辅助列表 |

### 6.3 裁剪态

`ImageCropper.get_state()` 返回：

```python
{
    "image": QImage,
    "crop": QRectF,          # 注意：显示坐标，不是原始图像坐标
    "zoom": float,
    "shape": "square|rounded|circle",
    "radius": float,         # 0.0 ~ 0.5
}
```

`_save_crop_state()` / `_restore_crop_state()`：

- 切换盘时保存当前 cropper 状态到旧盘的 identity。
- 切到目标盘时恢复目标盘状态。
- 恢复时**强制用当前全局形状/弧度覆盖目标状态中的 shape/radius**，实现“多选样式同步”。
- 描边开关/颜色/宽度、阴影开关/四项参数、注册表复选框、主题等属于全局 UI，不进入每盘状态。

> 这是用户明确选择的产品语义：**图片/裁剪按盘独立，样式同步到所有选中盘**。如果未来要做“每盘独立样式”，必须改这里，不能只改 UI。

### 6.4 重要坐标约定

`ImageCropper._crop` 和 `_press_rect` 是**控件显示坐标**，不是图片像素坐标：

- `_image_rect()` 根据控件大小、16px padding、图片宽高比、`_zoom` 计算图片显示区域。
- `cropped_pil()` 再把显示坐标反算成原图像素坐标。
- `resizeEvent` 负责在控件尺寸变化时按图像坐标比例迁移裁剪框。
- `set_state()` 恢复状态时假设状态中的 crop 坐标与当前控件尺寸/缩放体系一致；跨窗口尺寸恢复存在潜在风险（见风险章节）。

---

## 7. UI 结构

### 7.1 窗口

- 默认：1280×800；最小：1200×720。
- 三栏：左 330px 固定，中间自适应，右 300px 固定。
- 顶部：标题、作者徽章、管理员状态、主题选择、刷新盘符。
- 底部：状态栏 + 作者/ BiliBili 链接。

### 7.2 左侧：磁盘/卷标

- `DriveListWidget`（继承 `QListWidget`）：
  - `ExtendedSelection`：Ctrl/Shift 多选。
  - 行高 52px；`DriveRowDelegate` 自绘两行。
  - 第一行：`E: 卷标` + U 盘 ★。
  - 第二行：类型 · 容量 · 自定义状态。
  - `DriveRowDelegate` 先把 `\u2028/\u2029` 还原成 `\n`；这是 Qt 列表把换行规范化后第二行消失的修复。
- 行级拖放：`DriveListWidget.imageDropped(int, str)` → `MainWindow._on_image_dropped()`。
- 详情：`lbl_drive_info` RichText；卷标用 `html.escape`，主题颜色由 `theme` 决定。
- 占用条：`usage_bar` 0~1000。
- 改名：`QLineEdit` + 改名按钮；固定盘改名会确认，可移动盘不确认。

### 7.3 中间：裁剪

- 顶部：`选择图片`、`重置裁剪`、`取消编辑`、`锁定 1:1`。
- 形状分段按钮：方形 / 圆角 / 圆形；圆角滑块 0~50%。
- `ImageCropper` 画布：
  - 棋盘格背景；
  - 图片自适应显示（16px padding）；
  - 半透明遮罩按形状挖空；
  - 九宫格辅助线；
  - 四角/四边手柄；
  - 预览态/空态/裁剪态三种绘制分支。
- 底部提示栏：拖角、Alt、Ctrl、Shift、1/2/3、Enter、Esc。

### 7.4 右侧：参数与操作

- 滚动区只放参数；**操作按钮固定在滚动区外**，避免窗口矮时被滚走。
- `preview_256`：176px 棋盘格预览，显示当前效果。
- `当前形状：...`。
- 描边：复选框 + 色块 + 宽度滑块（1~24）。
- 阴影：复选框 + 方位/距离/透明/模糊四行。
- 注册表复选框：默认勾选，只有固定盘会真正写。
- 固定操作按钮：
  - `确定并应用图标`（Primary，蓝）
  - `导出图片文件`
  - `恢复默认图标`（Danger，红边）
  - 非管理员时显示 `以管理员身份重启`
- 圆角预设、刷新图标缓存、批量应用、回滚图标在 v2.12 已删除，不要误加回来。

### 7.5 QSS / 主题

- 主题字典：`THEME_DARK` / `THEME_LIGHT`，键包括 bg/panel/panel_alt/border/text/text_dim/accent/danger/success/scroll。
- `build_stylesheet(t)` 负责所有 objectName 样式。
- 主题三态：`auto` / `dark` / `light`；`auto` 用 `QGuiApplication.styleHints().colorScheme` 或调色板亮度。
- `QSettings` 持久化主题和窗口几何。
- **对象名精确样式**很重要：
  - `QWidget#ActionBox`、`QWidget#RightInner`、`QWidget#RightViewport` 只让容器透明，不能用内联 `background: transparent` 作用于所有子控件，否则会把 Primary 按钮背景覆盖成空白（BUG-054）。
  - `QCheckBox::indicator` 使用 `src/check.png`，避免 Qt QSS 状态缓存导致勾选指示器消失（BUG-055）。

---

## 8. 核心流程

### 8.1 扫描/刷新

```text
_refresh_drives()
  -> scan_drives()
  -> drive_list.clear()
  -> 无盘：插入不可选提示项，_reset_drive_ui()
  -> 有盘：逐行 QListWidgetItem，setCurrentRow(保留 identity 或 0)
```

### 8.2 选盘 / 每盘状态

```text
_on_drive_selected(row)
  -> 旧盘：_save_crop_state()
  -> 新盘：_current = d
  -> custom_icon_status() / describe_icon_status_from()
  -> 渲染左栏信息、占用条
  -> _restore_crop_state(d) → 有暂存裁剪就恢复
  -> 否则 _show_drive_preview(d)（预览态）
```

### 8.3 导入图片 / 行级拖放

- 方式 A：点“选择图片” → `QFileDialog.getOpenFileName` → `_load_image(path)`。
- 方式 B：拖到主窗口任意位置 → `MainWindow.dropEvent` → 当前盘 `_load_image(path)`。
- 方式 C：拖到左侧某一行 → `DriveListWidget.dropEvent` → `imageDropped(row, path)` → `_on_image_dropped()`：
  - 清空选择、选中该行；
  - 只把图片挂到该盘；
  - **不自动写盘**；
  - 状态栏提示“可继续裁剪后应用”。

`_load_image()`：

```text
QImageReader(path)
  setAutoTransform(True)   # EXIF 方向
  cropper.set_image(img)   # reset zoom/crop
  enable crop/apply/export/cancel
  cropper.setFocus()
  _update_previews()
```

### 8.4 裁剪交互

- 拖框内：移动。
- 拖角/边：缩放；锁定 1:1 时只显示四角。
- `Alt`：中心对称缩放。
- `Ctrl`：对边同步。
- `Shift`：拖角强制正方形。
- 默认：只动被拖边，到图片边界停，不推对侧。
- 滚轮：缩放画布，以控件中心为锚点；同步缩放裁剪框，避免漂移。
- 方向键：裁剪框整体移动 1px；Shift 10px；`_clamp_crop` 限制在图片显示区域内。
- 键盘：Esc 取消、Enter 应用、1/2/3 切形状（输入框聚焦时不抢键）。

### 8.5 预览合成

```text
cropper.cropped_pil(512, apply_mask=False)
  -> 得到当前裁剪源图（不施加形状）
compose_frame(base, fw, fh, 512, shape, radius, stroke, color, shadow)
  -> 按阴影预留 6% margin（小于 32px 不画阴影）
  -> resize
  -> 非方形应用形状蒙版
  -> apply_stroke()
  -> 居中 paste
  -> apply_shadow()
resize_rgba(frame, 176)
pil_to_qpixmap()
preview_256.setPixmap()
```

- `_preview_timer` 30ms 合并拖动期间的预览，避免每像素完整合成。
- `_source_pil()` 缓存整图 QImage→PIL，拖动裁剪时复用。
- `_update_previews()` 在每次实际刷新时做 512 基图合成；大图+阴影可能几十毫秒，仍在 UI 线程。

### 8.6 应用图标（单盘/多选）

```text
_apply_icon()
  -> 检查当前 cropper 是否有图
  -> 计算 targets：选中行；若 _current 不在 _drives 则回退到 _current
  -> _save_crop_state() 保存当前编辑盘
  -> 全局样式：shape / radius / stroke / shadow
  -> for d in targets:
       检查 root 存在、卷身份
       state = _crop_states[d.identity]
       无 state → 失败“没有挂载图片”
       pil = _render_crop_state(state)   # 临时切 cropper 渲染后恢复
       _write_icon_to(d, pil, 全局样式, refresh=False)
       成功后 pop 该盘 state
  -> 所有成功盘 refresh_shell(rebuild_cache=False)
  -> 只要有一个成功 run_ie4uinit() 一次
  -> _refresh_drives()
  -> 当前盘 _show_drive_preview()
  -> 单盘成功弹详细路径；多盘/失败弹汇总
```

关键语义：

- **每个目标盘使用自己的图片/裁剪**（`_crop_states`）。
- **形状/描边/阴影/颜色使用当前全局样式**；用户明确选择“多选时样式同步”。
- 当前实现没有“应用前确认”对话框；点按钮即写。
- 目标盘没有图片时不会自动用当前盘图片填充，会记录失败/跳过。
- `_render_crop_state` 临时修改共享 cropper，渲染后恢复；这是当前最脆弱的实现点之一。

### 8.7 写盘细节 `_write_icon_to`

```text
root = entry.root
ico = root\drive_icon.ico
inf = root\autorun.inf
tmp_ico = ico.<pid>.tmp
tmp_inf = inf.<pid>.tmp

1. os.access(root, W_OK) 检查
2. serial 复核（防热插拔串盘）
3. 清 ico/inf/tmp 的隐藏/系统/只读属性
4. 删除旧版 .drive_icon.ico
5. 如果已有第三方 autorun.inf（无本工具 marker、内容非空）：
      备份为 autorun_backup_YYYYmmdd_HHMMSS.inf
6. 生成 autorun 内容：
      ; Generated by DriveIcon Studio - do not edit
      [Autorun]
      Icon=drive_icon.ico,0
      Label=<安全清洗后的卷标>
7. save_multi_size_ico(pil, tmp_ico, ...)
8. 以 UTF-16 写 tmp_inf（自动 BOM）
9. 给 tmp 加隐藏+系统属性
10. clear 目标属性
11. os.replace(tmp_ico, ico)
12. os.replace(tmp_inf, inf)
13. finally 清理残留 tmp
14. 给最终 ico/inf 加隐藏+系统
15. 固定盘且勾选注册表：_write_registry()
16. refresh=True 时 refresh_shell()
17. 返回 {ico_path, inf_path, reg_msg, backup_note}
```

**注意**：ICO 和 INF 各自是原子的，但两者之间、以及注册表写入之间**不是跨对象事务**。如果第二个 replace 失败，可能出现“新 ICO + 旧/无 autorun”的中间状态。当前没有事务补偿。

### 8.8 恢复默认

```text
_restore_icon()
  -> 当前盘存在 + identity 校验
  -> QMessageBox 确认
  -> 若存在 autorun.inf 且含本工具 marker：
       删除它
       找最新 autorun_backup_*.inf，复制回来
  -> 若 autorun 是第三方的：保留，不删
  -> 删除 drive_icon.ico / .drive_icon.ico / drive_icon_prev.ico
  -> 删除注册表 DriveIcons\<盘符>（只删 DefaultIcon，再尝试删空盘符键）
  -> refresh_shell()
  -> 清 _crop_states，刷新列表，回到图标预览
  -> 弹清理汇总；注册表权限不足会提示
```

- 如果第三方 autorun 备份还原成功，会清掉所有备份；失败则保留备份。
- 没有“上一版自定义 ICO”备份；v2.12 已移除回滚功能。
- `drive_icon_prev.ico` 只是旧版本遗留，恢复时清理。

### 8.9 导出图片文件

```text
_export_ico()
  -> 有裁剪图：使用当前 cropper
     无裁剪图：读当前盘 drive_icon.ico / .drive_icon.ico（必须是有效 ICO）
  -> 选择父目录（QFileDialog.getExistingDirectory）
  -> 创建 <父目录>\driveicon_<盘符>\
  -> 有裁剪：save_multi_size_ico(folder\icon.ico)
             _export_png_set(folder)  # 16..256 七张
  -> 无裁剪：copy2 源 ico → folder\icon.ico
             clear attrs
             _export_png_set_from_ico  # 按源 ICO 的层导出 PNG
  -> 提示文件夹、ICO 大小、PNG 数量
```

- 导出按钮在预览态也可用（不是禁用）。
- 无裁剪且当前盘没有有效 ICO → 警告，不打开目录选择。
- 0 字节/非 ICO 会被 `_valid_ico` 拒绝。
- 导出文件不继承隐藏/系统/只读属性。

### 8.10 改卷标

```text
_rename_drive()
  -> identity 校验
  -> 名称未变化：直接提示
  -> validate_label(label, fs)
  -> 固定盘：确认框；可移动盘不确认
  -> kernel32.SetVolumeLabelW
  -> update_autorun_label()：只有本工具 marker 的 autorun 才更新 Label=
  -> refresh_shell()
  -> 刷新列表/提示
```

校验：

- 最长 32 字符；FAT/exFAT 最长 11。
- 禁止 `\ / : * ? " < > |`。
- 禁止控制字符、换行、`\u2028/\u2029`。
- 空字符串允许（清空卷标）。
- autorun Label 写入前再次 `safe_autorun_label()` 清洗，防注入额外键。

### 8.11 颜色选择器 / 屏幕吸管

当前已从原生 `QColorDialog.getColor()` 改为自定义组件：

```text
MainWindow._pick_stroke_color()
  -> original = _stroke_color
  -> ColorPickerDialog(original)
  -> dialog.colorPreviewChanged -> _preview_stroke_color()
       _stroke_color = preview
       _update_stroke_button()
       _schedule_previews()       # 30ms debounce
  -> Accepted: _stroke_color = dialog.color()
  -> Rejected: _stroke_color = original
  -> _update_previews()
```

`ColorPickerDialog`：

- `ColorSquare`：HSV 色块，横向饱和度、纵向明度；拖动十字 emit `colorChanged`。
- 色相 QSlider 0~359。
- A 通道 QSlider 0~255，长条可拉；标签显示数值和百分比。
- 基础色块十二个。
- `拾取屏幕颜色`：
  - 隐藏对话框；
  - `ScreenColorPicker` 全屏透明覆盖层；
  - 打开时抓取当前屏幕一次作为采样源；
  - 鼠标移动 → `colorPreviewChanged` → 对话框/主窗口实时预览；
  - 左键/Enter 选中，右键/Esc 取消；
  - 屏幕颜色是 RGB，A 使用进入吸管前的 alpha。
- 取消恢复原色；确定保留。

**已知限制**：屏幕吸管使用打开瞬间的截图，不是持续实时抓屏；多显示器只在鼠标所在屏幕创建覆盖层。

### 8.12 主题 / 提权 / 日志

- 主题：`QSettings` 保存 `theme_mode` / `geometry`；系统主题变化通过 `styleHints().colorSchemeChanged` 驱动 auto 模式。
- 提权：`ShellExecuteW(None, "runas", ...)`；成功则退出当前进程；失败提示右键管理员。
- 日志：`%LOCALAPPDATA%\DriveIconStudio\app.log`；全局 `sys.excepthook` 记录并弹错误框。
- 中文翻译：从 `_MEIPASS` 或 Qt translations 目录加载 `qtbase_zh_CN.qm`。

---

## 9. 图像算法

### 9.1 形状蒙版 `shape_mask`

- 支持 `int` 或 `(w,h)`；非正方形。
- 方形直接返回全 255。
- 圆角 0% 退化为全 255。
- 圆形/圆角按 `SUPERSAMPLE=4` 在高 4 倍画布绘制，再用 LANCZOS 缩回，获得抗锯齿。
- 圆角半径为 `min(w,h) * ss * radius_percent`，上限 `min(big)//2`。

### 9.2 `apply_shape_mask`

- 只处理 RGBA。
- 与原 Alpha **相乘**，不是覆盖：

```python
out.putalpha(ImageChops.multiply(img.getchannel("A"), mask))
```

这保证透明 PNG 的形状外仍然透明，而不是被填成不透明。

### 9.3 `apply_stroke`

- 沿形状外轮廓内侧画等宽带。
- `pad = clamp(stroke_px, 1, min(w,h)//4)`。
- `full = shape_mask(w,h)`，`inner_mask = shape_mask(w-2pad,h-2pad)`。
- `band = full - inner_canvas`。
- 原图缩到 inner 区域并乘 inner alpha。
- 色带 paste 到 band。
- 最后整体 alpha 乘 full。
- 描边颜色支持 4 元组 alpha。
- **已知细节问题（BUG-043）**：半透明描边与抗锯齿内边缘叠加时，颜色可能压到原图边缘；视觉细节，未修。

### 9.4 `apply_shadow`

- 参数：距离、方位角、不透明度、模糊。
- 将 alpha 通道按 `(distance*cos(angle), distance*sin(angle))` 平移。
- 高斯模糊 `GaussianBlur(blur)`。
- opacity < 100 时按比例乘 alpha。
- 生成黑色阴影层，`Image.alpha_composite(shadow, img)` 叠加在原图下。
- 小于 `SHADOW_MIN_SIZE=32` 不画阴影，避免小图更糊。

### 9.5 `compose_frame`

- 阴影存在时按短边留 `SHADOW_MARGIN=6%`，上限短边 1/3；不留 1px 假边距。
- 源图 resize 到 `aw×ah`。
- 非方形形状先 mask。
- 描边按 `scale_ref/256` 缩放（`scale_ref` 通常等于当前帧边长）。
- 居中 paste 到 frame。
- 阴影距离/模糊按同样比例缩放。
- 输出 RGBA 帧。

### 9.6 七层 ICO

- `ICO_SIZES`：16,24,32,48,64,128,256。
- 每层按源裁剪宽高比生成 `fw×fh`（非正方形不拉伸）。
- 每层单独 `compose_frame`，独立重采样、独立蒙版、独立描边/阴影。
- 手工拼 ICO：

```text
ICONDIR (6 bytes: reserved=0, type=1, count=7)
ICONDIRENTRY * 7 (16 bytes each: w,h,colors,reserved,planes,bpp,size,offset)
PNG payload * 7
```

- 宽/高 256 在目录项中写 0。
- 写入后用 Pillow 打开校验层数必须为 7。
- `_write_ico_file()` 是底层容器写入函数。

---

## 10. Windows 集成

### 10.1 Win32 API

| 功能 | API |
|---|---|
| 枚举盘符 | `kernel32.GetLogicalDriveStringsW` |
| 盘类型 | `kernel32.GetDriveTypeW` |
| 卷标/文件系统/序列号 | `kernel32.GetVolumeInformationW` |
| 容量 | `kernel32.GetDiskFreeSpaceExW` |
| 文件属性 | `kernel32.SetFileAttributesW` |
| 改卷标 | `kernel32.SetVolumeLabelW` |
| 管理员判断 | `shell32.IsUserAnAdmin` |
| 提权重启 | `shell32.ShellExecuteW(..., "runas", ...)` |
| Shell 通知 | `shell32.SHChangeNotify` |
| 图标缓存 | `%WINDIR%\System32\ie4uinit.exe -show` |
| 注册表 | Python `winreg`（HKLM） |

### 10.2 autorun.inf

- 文件名：`autorun.inf`。
- 内容固定头部 marker：

```ini
; Generated by DriveIcon Studio - do not edit
[Autorun]
Icon=drive_icon.ico,0
Label=<卷标>
```

- 编码：UTF-16 LE + BOM（`open(..., encoding="utf-16")`）。
- 读取兼容：UTF-16 BOM / UTF-16LE 无 BOM / UTF-16BE / UTF-8 BOM / UTF-8 / GBK / latin1。
- 只有 marker 属于本工具时才视为“自家 autorun”，恢复/更新 Label 才敢动。
- 第三方 autorun 会备份成 `autorun_backup_时间戳.inf`，恢复时尽量还原。

### 10.3 注册表

- 路径：`HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\DriveIcons\<盘符>\DefaultIcon`
- 值：`(默认) = E:\drive_icon.ico,0`
- 只对 `DRIVE_FIXED` 写；可移动盘跳过，避免拔盘后残留。
- 删除时：
  - 先删 `DefaultIcon`；
  - 再尝试删 `<盘符>` 键；
  - 如果盘符键下还有别的子键，保留，不整体报错。
- 读取 `registry_icon_path()` 会检查目标文件是否存在；不存在返回 `None`（BUG-040 修复）。

### 10.4 Shell 刷新

`refresh_shell(letter, rebuild_cache=True)`：

```text
SHCNE_ASSOCCHANGED (IDLIST)
SHCNE_MEDIAINSERTED (path)
SHCNE_UPDATEDIR (path)
SHCNE_UPDATEITEM (path)
ie4uinit -show（rebuild_cache=True 时）
SHCNE_UPDATEITEM (path)
```

- 批量应用：每个成功盘 `refresh_shell(..., False)`，最后 `run_ie4uinit()` 一次。
- 图片写入后文件属性：隐藏 + 系统 + 存档。

---

## 11. 测试体系

### 11.1 测试文件

| 文件 | 当前结果 | 说明 |
|---|---|---|
| `src/smoke_test.py` | **167 / 167** | 形状/Alpha/ICO/autorun/预览/交互/阴影/主题等主路径 |
| `src/regression_test.py` | **67 / 67** | 修复回归 + 2.13 新功能：颜色选择器、方向键、行拖放、每盘独立图片 |

测试环境：

- `QT_QPA_PLATFORM=offscreen`。
- 主要使用 `QApplication.sendEvent`、`QTest` 风格事件、`widget.grab().save()`。
- 测试结果在 `%TEMP%\driveicon_regression_results.json`。

### 11.2 覆盖重点

**smoke_test** 主要分组：

- 基础构建/盘符扫描/窗口；
- 方形/圆形/圆角 25%/0%/50% 的四角 Alpha 与中心 Alpha；
- 七层 ICO 逐层尺寸/Alpha；
- QPainter 动态挖空、预览框棋盘格；
- autorun 编码、图标状态检测；
- 导出文件夹；
- 假盘符端到端应用；
- 画布预览/裁剪态、应用后退出裁剪；
- 磁盘图标预览清晰度；
- 每盘裁剪态、形状控件禁用、卷标校验/同步、取消编辑、比例锁定；
- 描边算法、主题、品牌、真实鼠标交互、非正方形输出、阴影；
- 小尺寸清晰度、描边透明度、页脚；
- 导出不置灰、无回滚备份、多选应用、旧功能已移除。

**regression_test** 重点：

- 导出按钮 `.click()` 路径与 PNG/ICO 同文件夹；
- 布局/按钮可见性/旧按钮移除；
- 透明源图 Alpha、阴影 6% 边距、方形阴影可见；
- 同盘符换设备 identity；
- resize/滚轮无漂移；
- 键盘/按钮同步、输入框不抢键；
- 颜色选择器实时信号、A 通道滑条、主预览接收实时色；
- 方向键 1px/Shift 10px；
- 0 字节/legacy/无裁剪导出；
- 编码/标签注入、主题颜色、原子写/文件锁；
- 恢复默认确认/第三方 autorun/备份清理；
- 可移动盘不写注册表、固定盘写；
- EXIF 方向、PIL 缓存性能；
- 行拖放只挂图不写盘；
- 每盘独立图片（D3 蓝色 / D4 红色，中心像素验证）；
- 空盘 UI 复位。

### 11.3 真实环境测试（历史记录，非当前自动测试）

`BUG_REPORT.md` 记录了：

- 真实 U 盘 E: exFAT 56.6GB（数据分区）+ F: FAT 297.8MB（PE 启动分区）。
- E: 临时目录 19/19、真实 U 盘后修复 54/54、D: NTFS 临时目录 13/13、只读/卷标 18/18。
- F: 全程只读，没有写入。
- 真实 Shell `SHGetFileInfoW` 验证 autorun/注册表生效；Windows 平台 `QFileIconProvider` 与盘上 ICO 基本一致。
- offscreen 下 `QFileIconProvider` 返回 Qt 通用回退图标，不能用来判断 Shell 实际图标。

### 11.4 测试盲区

- 没有 pytest/CI；没有自动跑 PyQt6 全量回归。
- 行拖放的测试直接调用 `_on_image_dropped()`，不是完整 `QDropEvent` 路径。
- 颜色选择器的屏幕吸管只做过类/流程冒烟，没有稳定的自动化 UI 测试。
- 没有覆盖“真实系统盘/PE 盘误写”的破坏性测试（也不应该做）。
- `smoke_test.py` 中仍有历史直接调用 `_export_ico()` 的断言，按钮路径主要由 regression 覆盖。

---

## 12. 构建与发布

### 12.1 版本资源

- `src/version_info.txt`：
  - `filevers=(2,13,0,0)`
  - `prodvers=(2,13,0,0)`
  - `FileVersion = 2.13.0`
  - `ProductVersion = 2.13.0`
  - CompanyName=ST2ange
  - InternalName/OriginalFilename=DriveIconStudio
- `src/main.py` 文件头、`__version__`、窗口标题、状态栏同步。

### 12.2 PyInstaller 产物

- 单文件、无控制台、要求管理员。
- `app.ico` + `check.png` 必须 `--add-data`；`qtbase_zh_CN.qm` 由 PySide6 hook/翻译路径提供。
- 当前 exe 约 55MB，启动有 onefile 解包过程。
- 当前 exe 没有 offscreen 插件；`QT_QPA_PLATFORM=offscreen` 只适用于源码测试，不适用于 exe 无头运行。

### 12.3 应用图标

- `src/make_icon.py` 用 Pillow 生成 `app.ico`：
  - 蓝色渐变圆角铭牌；
  - 白色驱动器实体、开槽、LED；
  - ST2 负空间文字；
  - 四角裁切角标；
  - 7 层 16/24/32/48/64/128/256，48+ 全要素、32 去文字、≤24 纯剪影。
- 生成 `app.ico`；运行脚本还会产出 preview PNG（不属于运行必需）。

---

## 13. 已知限制、风险与技术债

### 13.1 P0 / 必须先讨论

1. **没有系统盘/PE 盘硬保护**
   - 代码只检查 `os.access(root, W_OK)` 和卷身份，不会阻止用户选择 `C:` 或 PE 的 `F:`。
   - 用户明确要求测试不写 F:，但当前是操作纪律，不是代码保护。
   - 如果架构升级，建议增加显式的 `DrivePolicy`：系统盘、PE/启动盘、只读盘、用户标记的保护盘；至少在大写入前二次确认/拒绝。

2. **跨文件/注册表没有完整事务**
   - ICO 和 autorun 各自原子，但两者之间、注册表写入之间没有补偿。
   - 如果第二个 replace 或注册表失败，可能出现“新 ICO + 旧/无配置”的中间状态。
   - 目前没有回滚功能；不要假设可以恢复上一版自定义图标。

3. **没有上一版自定义图标备份**
   - v2.12 按需求移除了回滚；`drive_icon_prev.ico` 只在恢复时清理旧遗留。
   - 用户要回退只能自己保留原 ICO，或恢复默认。
   - 如果架构 AI 建议“加回滚”，必须先确认产品决策，不能直接恢复旧功能。

4. **单文件 + UI 线程同步**
   - 512 预览合成、七层 ICO、写盘、`ie4uinit` 都在 UI 线程。
   - 大图+阴影时拖动预览可能几十毫秒；批量盘/慢 U 盘/被杀毒扫描时可能明显卡顿。
   - 目前没有进度框/取消/后台线程。

### 13.2 P1 / 结构性问题

5. **裁剪状态是显示坐标**
   - `_crop` 依赖当前控件尺寸/zoom；`resizeEvent` 做了补偿，但每盘状态被保存时若窗口尺寸不同，恢复可能偏移。
   - 更稳的设计是把裁剪保存为原图像素坐标或归一化比例。

6. **`_render_crop_state()` 临时切换共享 cropper**
   - 多选应用时为了渲染每个盘，临时 `set_state` 当前 cropper，再恢复；期间 blockSignals。
   - 这是单例 UI 状态被当作渲染服务使用，脆弱；未来应抽出纯函数/独立渲染器。

7. **每盘样式不独立是有意设计**
   - 用户选择“多选时样式同步”，所以形状/描边/阴影/颜色是全局；图片/裁剪按盘。
   - 不要误以为所有 editor state 都按盘保存。`_restore_crop_state` 会强制用当前全局 shape/radius 覆盖目标状态。

8. **颜色吸管是静态截图**
   - 打开时抓一次当前屏幕；鼠标移动从该图采样。
   - 打开后桌面变化不会反映；多屏只覆盖鼠标所在屏幕。
   - 这不是 bug，但架构 AI 需要知道限制。

9. **颜色选择器/吸管的自动化覆盖不足**
   - 自定义 `ColorPickerDialog` 的实时信号/A 通道有测试；
   - 屏幕吸管主要靠手动/冒烟；没有跨屏/高 DPI/权限窗口的稳定测试。

10. **行拖放真实事件未自动测试**
    - 只测试 `_on_image_dropped()` 的业务结果；没有构造完整 `QDropEvent`。
    - 目标行命中、拖拽光标、拖到空区等边界未覆盖。

11. **文档/历史测试数会漂移**
    - `BUG_REPORT.md` 保留 v2.11/v2.12 的历史测量值（169/57 等），当前基线是 167/67。
    - README 更新日志里 v2.12 的“57 项”是历史值；v2.13 是 67。
    - 交给架构 AI 时以本文件和当前测试输出为准。

### 13.3 P2 / 代码质量

12. **仍有少量未使用导入/死代码**（BUG-037 残项）。
13. **`apply_stroke` 的半透明内边缘混色**（BUG-043）。
14. **没有 git/CI/自动构建校验**，版本、测试数、exe 可能不同步。
15. **没有持久化会话**：关闭应用后图片/裁剪全部丢失；只有主题和窗口几何持久化。
16. **没有进度/取消/重试**：批量写入失败只汇总，不提供逐盘重试。
17. **第三方 autorun 备份策略**：只保留多个时间戳备份；恢复成功会清掉所有备份；失败保留。需要产品确认是否符合预期。
18. **系统盘/PE 盘 UI 无警告**：即使不写，至少应在选择时提示风险。

---

## 14. 产品决策与“不要误改”的约束

这些是用户明确表达或当前版本已确认的行为，架构调整前需要保留或先征得确认：

1. **不再提供**圆角预设、刷新图标缓存按钮、批量应用按钮、回滚图标按钮。
2. **多选应用**：Ctrl/Shift 多选后点一次应用；每盘图片/裁剪独立，形状/描边/阴影/颜色同步。
3. **拖图到磁盘行**：只挂图并选中，不自动写盘；用户要再点应用。
4. **颜色透明度**：颜色选择器的 A 通道用长条滑杆；拖动/吸管时主预览实时变化；取消恢复原色。
5. **方向键**：1px；Shift 10px；移动裁剪框，不缩放。
6. **U 盘只写 autorun**，固定盘才写注册表；`chk_registry` 默认勾选。
7. **无确认应用**：点“确定并应用图标”即写入；恢复默认有确认。
8. **无回滚/无旧图标备份**：恢复默认只清理本工具配置并还原第三方 autorun。
9. **Win32 不引入 pywin32**：保持 ctypes 直接调用。
10. **单文件分发**：如果拆分模块，最终仍应能 PyInstaller onefile 打包，且 `app.ico`/`check.png` 不能漏。

---

## 15. 给架构 AI 的重点建议（可选，不代表已实现）

### 15.1 推荐的模块边界

如果未来拆分，建议优先按“可测试的纯逻辑”拆：

```text
driveicon/
  win32.py          # ctypes API / attributes / shell notify
  model.py          # DriveEntry / identity / status / label validation
  imaging.py        # masks / compose / ICO writer / PNG export
  cropper.py        # ImageCropper（显示坐标 <-> 图像坐标）
  colorpicker.py    # ColorSquare / ColorPickerDialog / ScreenColorPicker
  state.py          # DriveSession / per-drive editor state / style policy
  writer.py         # IconWriter：原子写、备份、恢复、事务边界
  ui/
    main_window.py
    drive_list.py
    preview.py
  tests/
```

拆分后仍保留 `main.py` 作为入口薄壳，避免破坏 onefile 分发。

### 15.2 最值得先做的架构改动

1. **Drive policy / safety**
   - 明确允许/禁止写哪些盘；对系统盘/PE 盘/可移动盘给不同权限。
   - 至少提供 `dry_run` 和明确确认。
2. **EditorState 归一化**
   - 裁剪用原图像素坐标/归一化坐标保存，不依赖控件尺寸。
   - 把 `image/crop/zoom` 与 `style` 分开；样式同步策略显式配置。
3. **IconWriter 服务**
   - 输入：DriveEntry + 渲染参数 + 图片。
   - 输出：结果/错误/事务状态。
   - 负责临时文件、属性、autorun/注册表、备份、清理；UI 只展示结果。
4. **异步渲染/写入**
   - 用 QThread/任务队列做 512 预览、ICO 生成、批量写盘；主线程只更新 UI。
   - 加进度、取消、逐盘失败重试。
5. **测试与构建**
   - 把自写 check 迁到 pytest（或保留但加 CI 入口）。
   - 增加真实 QDropEvent、颜色选择器模态/吸管、路径/权限/多屏测试。
   - 加 `build.ps1`/CI，固定版本、资源、SHA 校验。

### 15.3 不建议优先做的事

- 为了“架构漂亮”直接重写整个 UI；当前单文件虽大，但主路径测试覆盖不错。
- 恢复已移除的圆角预设/批量/回滚按钮；这是产品决策，不是技术债。
- 在没有安全策略前增加更多“自动写入”路径；已有误写系统盘/PE 盘风险。

---

## 16. 关键函数/类地图

> 行号随编辑漂移；优先按名称搜索。以下为 2.13.0 附近的定位。

### 16.1 Win32 / 元信息

| 符号 | 作用 |
|---|---|
| `resource_path()` | `_MEIPASS`/源码资源路径 |
| `app_icon()` | app.ico 或 exe 自身图标 |
| `is_admin()` / `relaunch_as_admin()` | UAC 判断/提权重启 |
| `get_logical_drives()` | 枚举盘符 |
| `get_drive_type()` / `get_volume_info()` / `get_disk_space()` | 盘信息 |
| `set_file_attributes()` / `clear_file_attributes()` / `set_hidden_system()` | 属性 |
| `shell_change_notify()` / `run_ie4uinit()` / `refresh_shell()` | Shell 刷新 |
| `validate_label()` / `safe_autorun_label()` / `set_volume_label()` / `update_autorun_label()` | 卷标 |
| `DriveEntry` / `scan_drives()` / `load_drive_icon()` | 数据模型/扫描/预览 |
| `_read_autorun_text()` / `registry_icon_path()` / `custom_icon_status()` / `describe_icon_status_from()` | 状态检测 |

### 16.2 图像

| 符号 | 作用 |
|---|---|
| `qimage_to_pil()` / `pil_to_qpixmap()` | Qt/PIL 转换 |
| `compose_frame()` | 裁剪图 → 单帧合成 |
| `save_multi_size_ico()` / `_write_ico_file()` | 七层 ICO |
| `shape_mask()` / `apply_shape_mask()` | 形状蒙版 |
| `apply_stroke()` / `apply_shadow()` | 描边/阴影 |
| `resize_rgba()` | 等比放入方形画布 |

### 16.3 控件

| 符号 | 作用 |
|---|---|
| `ImageCropper` | 裁剪画布、缩放、命中测试、方向键、状态 |
| `FlatComboBox` | 自绘箭头 |
| `DriveRowDelegate` | 两行盘列表 |
| `DriveListWidget` | 多选 + 行级图片拖放 |
| `PreviewBox` | 棋盘格预览 |
| `ColorSquare` | HSV 色块 |
| `ScreenColorPicker` | 全屏吸管 |
| `ColorPickerDialog` | 自定义取色器 |
| `MainWindow` | 全部业务编排 |

### 16.4 MainWindow 关键方法

| 方法 | 作用 |
|---|---|
| `_build_ui()` | 三栏 UI、控件创建/信号 |
| `_refresh_drives()` | 扫描/列表/当前盘 |
| `_on_drive_selected()` | 保存/恢复裁剪态，更新详情 |
| `_save_crop_state()` / `_restore_crop_state()` | 每盘状态 |
| `_show_drive_preview()` | 预览态 |
| `_load_image()` | 图片导入 + EXIF + 重置裁剪 + focus |
| `_on_image_dropped()` | 行拖放业务 |
| `_update_previews()` / `_schedule_previews()` | 预览合成/30ms 合并 |
| `_update_radius_enabled()` / `_repolish_checkboxes()` | 可用性/复选框样式 |
| `_pick_stroke_color()` / `_preview_stroke_color()` | 取色器交互 |
| `_write_icon_to()` | 单盘原子写 |
| `_render_crop_state()` | 临时渲染某盘状态 |
| `_apply_icon()` | 单/多盘应用 |
| `_export_ico()` | 导出文件夹 |
| `_restore_icon()` | 恢复默认 |
| `_rename_drive()` | 改卷标 |
| `keyPressEvent()` / `dragEnterEvent()` / `dropEvent()` | 窗口级输入/拖放 |

---

## 17. 术语表

| 术语 | 含义 |
|---|---|
| 裁剪态 | 某盘当前图片 + 裁剪框 + zoom + shape/radius |
| 预览态 | 不导入图片，只显示该盘当前图标 |
| 自家 autorun | 含 `AUTORUN_MARKER` 的 autorun.inf |
| 第三方 autorun | 无 marker、别的工具/PE 写的 autorun.inf |
| 卷身份 | `letter:serial`，用于防同盘符热插拔串盘 |
| 样式同步 | 多选时 shape/radius/stroke/shadow/color 使用同一套全局值 |
| 七层 ICO | 16/24/32/48/64/128/256 七个 PNG 帧手工封装 |
| 屏幕吸管 | 全屏透明覆盖层 + 屏幕截图采样 |

---

## 18. 交接结论

- **项目已经可用且测试覆盖不错**，主路径是“选盘 → 导入 → 裁剪/样式 → 应用/导出/恢复”。
- **当前最重要的不是加功能，而是安全边界**：系统盘/PE 盘保护、写入事务、撤销/备份策略、异步/进度。
- **当前最有价值的重构**：把“每盘编辑状态/渲染服务/写入服务/UI”拆开，同时保留单文件可分发。
- **不要凭 README/BUG_REPORT 的旧行号或旧测试数修改代码**；以当前 `main.py` 和 167/67 测试为准。
- 如果架构 AI 要提出改动方案，请先回答：是否写系统/PE 盘？是否保留无回滚策略？样式是全局还是每盘？是否允许 UI 线程同步写盘？这些会决定后续所有设计。
