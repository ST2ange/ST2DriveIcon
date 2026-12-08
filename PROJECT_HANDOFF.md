# DriveIcon Studio · 项目交底 / Architecture Handoff

> 面向对象：接手架构设计、代码指导或继续开发的 AI / 工程师。
> 目的：不依赖本机文件，也能快速理解项目目标、当前实现、数据流、约束、风险和可演进方向。
> 版本：**2.15.3**（2026-12-06）
> 当前事实优先级：`src/**` > 本文件 > `README.md` / `BUG_REPORT.md`。历史 BUG 条目可能保留修复前的旧行号和旧测试数，以“当前实现”章节为准。

---

## 0. 先读这 10 条

1. **这是一个 Windows 桌面工具**：给磁盘 / U 盘换图标、改卷标、导出 ICO/PNG，并恢复默认图标。
2. **不是分区、引导或数据工具**：只改盘根目录的 `drive_icon.ico` / `autorun.inf` 和注册表 `DriveIcons`，不格式化、不碰引导记录。
3. **架构已不是单文件**：`src/main.py` 是薄入口/兼容门面（约 90 行），实现位于 `src/driveicon/` 分层包；PySide6 优先，PyQt6 回退。
4. **写盘有安全边界**：`DrivePolicy` 会识别系统盘、PE/引导盘、只读卷；`IconWriter` 有 staging / commit / undo log 两阶段事务。
5. **UI 不再同步阻塞**：预览走 `QThreadPool`，写盘/恢复/导出走 `QThread`；主线程负责策略确认、弹窗和最终状态。
6. **热插拔自动刷新**：`WM_DEVICECHANGE` 经 350ms 防抖触发扫描；I/O 忙碌时延后到任务结束。
7. **关闭窗口有线程收尾**：`closeEvent` 停止定时器、作废预览 generation、取消 I/O 并等待线程/预览池结束，避免 `QThread: Destroyed while thread is still running`。
8. **当前测试基线**：`smoke_test.py` 172/172；`regression_test.py` 368/368；pytest 统一入口 2/2。
9. **构建已自动化**：根目录 `python build.py` 做版本/资源检查、测试门禁、PyInstaller 打包、EXE 版本与 SHA-256 验收。
10. **绿色便携**：预设 / 工程快照 / 设置 INI / 日志全部放在 `ST2DriveIcon.exe` 同级目录（`app_storage_dir()`），U 盘换盘符也不影响读取；只有目录不可写才回退 `%LOCALAPPDATA%`。
11. **图标内容指纹命名**：图标文件为 `drive_icon_<8hex>.ico`，内容变化即换名，彻底绕过 Windows 跨电脑图标缓存；旧版 `drive_icon.ico` / `.drive_icon.ico` 完全兼容。

---

## 1. 项目是什么

### 1.1 一句话

**DriveIcon Studio（ST2 の 磁盘个性化定制Tool）** 是一个 Windows 桌面应用：扫描本机磁盘，导入图片，裁剪成图标，生成 16/24/32/48/64/128/256 七层 ICO，写入 U 盘 `autorun.inf` 或本地盘注册表，让资源管理器显示自定义盘符图标。

### 1.2 目标用户与使用场景

- 想给 U 盘、移动硬盘、本地数据盘换图标的人。
- 想把图标导出成 ICO/PNG 套装，给文件夹、快捷方式、网页 favicon 用的人。
- 需要同时处理多块盘、每块盘用不同图片的人。
- 需要修改卷标（磁盘名称）并让名称跨电脑保留的人。
- 作者：**ST2ange | 基米奈 大肥鱼**；许可证 MIT。

### 1.3 明确的非目标

- 不修改磁盘数据、分区表、引导记录、文件系统。
- 不做驱动安装、系统美化、资源管理器替换。
- 不保证在企业策略禁用 AutoRun 的环境里 U 盘图标仍生效。
- 不是跨平台软件；Linux/macOS 无对应机制。

---

## 2. 当前交付状态

| 项目 | 状态 |
|---|---|
| 版本 | **2.15.3** |
| 入口 | `src/main.py`，约 97 行，薄入口 + re-export 门面 |
| 应用包 | `src/driveicon/`，核心与 UI 分层 |
| 发布 exe | `ST2DriveIcon.exe`，**55,183,441 B** |
| exe VersionInfo | FileVersion/ProductVersion = **2.15.3** |
| exe SHA-256 | `0EFD95662244A7EE380EF3F823FFD46666529DAA4BC88E70ED85E2B7A94A7B36` |
| EXE 形态 | PyInstaller `--onefile --windowed --uac-admin`，启动请求管理员权限 |
| 测试 | smoke 172/172；regression 368/368；pytest 2/2 |
| 数据存储 | 便携：`app_storage_dir()`（EXE 同级）；不可写才回退 `%LOCALAPPDATA%\DriveIconStudio` |
| 构建 | `python build.py`（测试门禁 + 打包 + 产物验收） |
| 代码管理 | 已初始化 Git；`.gitignore` 忽略构建、测试缓存和 exe |
| 构建缓存 | `build/`、`dist/`、`.spec`、`.pytest_cache/` 由构建脚本清理 |

> 版本号出现在 `src/driveicon/constants.py` 的 `__version__`、`src/version_info.txt`、README 和窗口标题。`build.py` 会检查 constants 与 version_info 的 FileVersion/ProductVersion 一致，不一致直接中止。

---

## 3. 目录与模块职责

```text
D:\DriveIconStudio\
├─ src\
│  ├─ main.py                         95 行   薄入口：日志、QApplication、MainWindow、兼容 re-export
│  ├─ driveicon\
│  │  ├─ __init__.py                   3 行
│  │  ├─ qt_compat.py                 53 行   PySide6 优先 / PyQt6 回退的 Qt 导入层
│  │  ├─ constants.py                135 行   版本、常量、resource_path、app_storage_dir
│  │  ├─ models.py                    84 行   DriveEntry / NormalizedCrop / RenderStyle
│  │  ├─ win32_api.py                627 行   纯 ctypes Win32、autorun、注册表、Shell、UIPI 拖放、图标探测
│  │  ├─ imaging.py                  331 行   纯 Pillow 图像、蒙版、描边、阴影、7 层 ICO、高清直出
│  │  ├─ session.py                  174 行   SessionStore / DriveDraft / DraftStateMap（含 pan）
│  │  ├─ policy.py                   131 行   DrivePolicy：READONLY / SYSTEM / BOOT_PE / NORMAL
│  │  ├─ presets.py                  161 行   风格预设持久化（便携数据目录）
│  │  ├─ projects.py                 340 行   每盘工程快照（source.png + project.json）
│  │  ├─ writer.py                   525 行   IconWriter：指纹命名、两阶段写盘、Undo Log、恢复、导出
│  │  └─ ui\
│  │     ├─ __init__.py                2 行
│  │     ├─ main_window.py          2763 行   UI 编排、异步、预设、工程快照、导出、UIPI、关闭确认
│  │     ├─ cropper.py               829 行   ImageCropper：归一化裁剪 + pan + Alt 准心缩放
│  │     ├─ color_picker.py          534 行   ColorSquare / ScreenColorPicker / ColorPickerDialog
│  │     ├─ dialogs.py               245 行   StyledMessageDialog / StyledInputDialog + 兼容桩桥接
│  │     ├─ export_dialog.py          97 行   导出自定义目录/文件夹名对话框
│  │     ├─ theme.py                 394 行   深/浅主题、系统主题检测、QSS（含 CompactBtn/页脚）
│  │     └─ widgets.py               407 行   DriveListWidget / DriveRowDelegate / PreviewBox / FlatComboBox
│  ├─ smoke_test.py                  851 行   172 项无头验收
│  ├─ regression_test.py            3078 行   368 项回归与第 12 步收官修复
│  ├─ make_icon.py                   163 行   生成 app.ico（非运行时）
│  ├─ app.ico                                应用/EXE 图标，必须 add-data
│  ├─ check.png                              QCheckBox 白色对勾，必须 add-data
│  └─ version_info.txt                       Windows 版本资源，2.15.3
├─ tests\
│  └─ test_all.py                     40 行   pytest 适配层：子进程串联 smoke/regression
├─ pytest.ini                                testpaths=tests
├─ build.py                          267 行   版本/资源/测试门禁 + PyInstaller + 产物验收
├─ review_screenshots\                       真实字体/颜色选择器/修复对比截图
├─ BUG_REPORT.md                             历史缺陷与修复记录
├─ README.md                                 对外说明/构建/更新日志
├─ 使用说明.txt                               面向最终用户的操作说明
├─ LICENSE                                   MIT
└─ PROJECT_HANDOFF.md                        本文件
```

### 3.1 关键边界

- `models.py` 只放纯数据，不导入 Qt Widgets。
- `imaging.py` 的渲染入口是纯函数，供主线程预览和 worker I/O 共用；worker 只输出 `PIL.Image` / `QImage`，绝不创建 `QPixmap`。
- `writer.py` 不依赖任何 `QWidget`，只做业务和文件/注册表 I/O。
- `ui/main_window.py` 负责策略前置检查、确认弹窗、任务调度和主线程 UI 收尾。
- `main.py` 保留大量 `from driveicon... import *`，是为了兼容旧测试和外部调用；新增逻辑应放到包内，不要继续堆到入口。

### 3.2 必须随包携带的资源

- `app.ico`：窗口/任务栏/EXE 图标；`resource_path()` 兼容源码和 `_MEIPASS`。
- `check.png`：QSS `QCheckBox::indicator:checked` 的白色对勾图片。漏打包会让勾选指示器只显示蓝底。
- `version_info.txt`：EXE 版本资源；`build.py` 会校验。

---

## 4. 运行环境、测试与构建

### 4.1 源码运行

```powershell
cd D:\DriveIconStudio
python src\main.py
```

运行依赖：

```text
Python 3.9+
PySide6
Pillow
```

不需要 `pywin32`：Win32 API 全部用 `ctypes` 直接调用 `kernel32` / `shell32` / `user32`。

### 4.2 测试

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
python src\smoke_test.py
python src\regression_test.py
pytest -q
```

- `smoke_test.py`：172/172。
- `regression_test.py`：368/368。
- `pytest -q`：2/2；`tests/test_all.py` 用子进程分别运行上述两个脚本并断言退出码和 `0 failed`，因此两套脚本仍可独立运行。
- `pytest` 不是运行时依赖；当前开发环境安装 pytest 9.2.0。
- 测试只使用临时目录、假盘符和 stub；**不写真实 C:/F:/HKLM**。

### 4.3 自动构建

```powershell
pip install pyinstaller pytest
python build.py
```

流水线：

1. 检查 `constants.py __version__` 与 `version_info.txt` 的 `filevers` / `prodvers` / `FileVersion` / `ProductVersion`。
2. 检查 `src/main.py`、`src/app.ico`、`src/check.png`、`src/version_info.txt`。
3. 测试门禁：smoke、regression、pytest；任一失败立即中止。
4. 执行 PyInstaller：
   `--noconfirm --onefile --windowed --name ST2DriveIcon --icon src/app.ico --uac-admin --version-file src/version_info.txt --paths src --add-data "src/app.ico;." --add-data "src/check.png;." --exclude-module tkinter --exclude-module PyQt5 --exclude-module PyQt6 src/main.py`
5. 确认生成 EXE，校验版本资源 = 2.15.3，复制到项目根目录，输出大小和 SHA-256。
6. 清理 `build/`、`dist/`、`.spec`、`.pytest_cache/`、`__pycache__/`。

`python build.py --skip-tests` 跳过测试门禁，仅用于已单独验证过的发布。

> 构建环境同时装了 PySide6 和 PyQt6，PyInstaller 不能同时收集两套绑定，所以命令中排除 PyQt6；源码的 PySide6 优先 / PyQt6 回退逻辑不变。PyQt6 回退探针仍通过。

---

## 5. 架构总览

### 5.1 模块关系

```text
                        ┌─────────────────────────────┐
                        │        MainWindow           │
                        │  UI 编排 / 策略 / 主线程收尾 │
                        └───┬───────────┬─────────┬───┘
                            │           │         │
                  ┌─────────▼──┐  ┌─────▼────┐  ┌─▼──────────────┐
                  │ SessionStore│  │DrivePolicy│ │ IOWorker (QThread)│
                  │ 状态唯一真源│  │ 风险判定  │ │ 写/恢复/导出      │
                  └─────┬──────┘  └──────────┘  └───────┬──────────┘
                        │                               │
          ┌─────────────┴──────────────┐        ┌───────▼────────┐
          │ DriveDraft / NormalizedCrop│        │   IconWriter   │
          └─────────────┬──────────────┘        │ 事务/Undo Log   │
                        │                       └───────┬────────┘
          ┌─────────────▼──────────────┐        ┌───────▼────────┐
          │ ImageCropper / PreviewBox  │        │ win32_api / 文件 │
          │ 显示投影 + 裁剪交互         │        │ 注册表 / Shell   │
          └─────────────┬──────────────┘        └───────┬────────┘
                        │                               │
          ┌─────────────▼──────────────┐                │
          │ PreviewTask (QThreadPool)   │                │
          │ 纯 PIL -> QImage -> 主线程  │                │
          └─────────────────────────────┘                │
                                                       ▼
                                        磁盘根目录 / HKLM / Shell 缓存
```

### 5.2 设计现状

- **分层模块化**：入口、数据模型、Win32、图像、会话、策略、事务、UI 已拆开。
- **单向状态中枢**：`SessionStore` 持有 drives / drafts / selection / active / style / write_registry；`MainWindow` 用兼容属性桥接旧代码。
- **纯函数渲染**：预览和 I/O 都通过 `render_cropped_pil` / `render_icon_pil` 纯函数，不再临时篡改共享 cropper。
- **服务层边界**：写盘/恢复/导出在 `IconWriter`，不弹窗；策略确认在主线程。
- **双通道后台**：`QThreadPool` 预览 + `QThread` I/O。
- **仍有兼容层**：`main.py` re-export、`DraftStateMap`、`MainWindow._drives/_current/_crop_states` 代理，是迁移遗留，不是新代码应依赖的 API。

---

## 6. 核心数据模型与状态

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

- `identity` 区分“同一盘符换了设备”，防止热插拔串盘。
- 序列号不可用时回退到根路径；`_entry_identity_ok` 在无法判断时放行。
- `scan_drives()` 过滤光驱/网络/无介质读卡器，可移动盘排在前面。

### 6.2 `NormalizedCrop` 与 `RenderStyle`

```python
@dataclass
class NormalizedCrop:
    x: float; y: float; w: float; h: float
    zoom: float = 1.0
    lock_aspect: bool = True
    def clamp(self) -> "NormalizedCrop": ...
    def to_pixel_box(self, img_w, img_h) -> tuple[int, int, int, int]: ...

@dataclass(frozen=True)
class RenderStyle:
    shape: str
    radius_percent: float
    stroke_px: int
    stroke_color: tuple[int, int, int, int]
    shadow: tuple | None
```

- `NormalizedCrop` 是跨控件尺寸稳定的几何真源；`ImageCropper._crop` 只是当前控件显示投影。
- `resizeEvent` 从 `_norm_crop` 重新投影，避免 resize/滚轮缩放漂移。
- `RenderStyle` 是 frozen 值对象，可安全传入 worker。
- 每盘图片/裁剪独立；形状/描边/阴影/颜色全局同步——用户明确选择的产品语义。

### 6.3 `SessionStore`

`src/driveicon/session.py` 是状态唯一真源：

| 字段/方法 | 作用 |
|---|---|
| `drives` | 最近扫描结果 |
| `drafts: dict[identity, DriveDraft]` | 每盘未保存草稿 |
| `active_identity` / `selected_identities` | 活跃盘与多选 |
| `style: RenderStyle` / `write_registry` | 全局样式与注册表选项 |
| `set_drives` / `set_selection` / `set_active_drive` | 单选/多选/清理拔出盘 |
| `set_draft` / `get_draft` / `pop_draft` | 草稿生命周期 |
| `has_applicable_draft` | 多选应用按钮可用性 |

`DriveDraft` 保存 QImage + NormalizedCrop + zoom，并缓存 `source_pil`；`ensure_pil()` 只在需要时转换。

`DraftStateMap` 是只读兼容视图，用于旧测试的 `_crop_states` 字典接口；新代码应直接用 `SessionStore`。

---

## 7. UI 结构

### 7.1 窗口

- 默认 1280×800；最小 1200×720。
- 左栏 330px、中间自适应、右栏 300px。
- 顶部：标题、作者徽章、管理员状态、主题选择、刷新盘符。
- 底部：状态栏 + BiliBili 链接。
- 主题三态 `auto/dark/light`，QSettings 持久化主题和几何。

### 7.2 左栏：磁盘/卷标

- `DriveListWidget` 支持 Ctrl/Shift 多选与行级图片拖放。
- `DriveRowDelegate` 自绘两行：盘符/卷标，类型/容量/自定义状态。
- 行拖放只挂载图片并选中该盘，**不自动写盘**。
- 详情、占用条、改名/卷标校验逻辑在 MainWindow。

### 7.3 中间：裁剪

- 选择图片、重置裁剪、取消编辑、锁定 1:1。
- 方形 / 圆角（0–50%）/ 圆形。
- 图片显示坐标与 NormalizedCrop 分离；方向键 1px，Shift 10px。
- 支持拖角/边、Alt 中心缩放、Ctrl 对边同步、Shift 强制正方形。
- 预览态显示磁盘当前图标；裁剪态显示编辑画布。

### 7.4 右侧：参数与操作

- 预览 176px 棋盘格。
- 形状、圆角、描边、阴影、注册表选项。
- 固定操作按钮：应用、导出图片文件、恢复默认图标、以管理员身份重启。
- 已移除且不得恢复：圆角预设、刷新图标缓存、批量应用、回滚图标。

### 7.5 QSS / 主题

- `THEME_DARK` / `THEME_LIGHT` 与 `build_stylesheet()`。
- `QWidget#ActionBox` 等容器使用 objectName 限定的透明样式；禁止内联 `background: transparent` 覆盖 Primary 按钮。
- 复选框使用显式 indicator + `check.png`，避免 Qt QSS 状态缓存导致指示器消失。

---

## 8. 核心流程

### 8.1 扫描 / 选盘

```text
_refresh_drives()
  -> win32.scan_drives()
  -> SessionStore.set_drives / 清理幽灵草稿
  -> drive_list 重建
_on_drive_selected(row)
  -> _save_crop_state() 保存旧盘
  -> SessionStore.set_active_drive
  -> 恢复该盘 DriveDraft，否则显示磁盘当前图标
```

### 8.2 导入图片 / 拖放

- 选择图片：`QFileDialog.getOpenFileName` → `_load_image(path)`。
- 拖到主窗口：`MainWindow.dropEvent` → 当前盘导入。
- 拖到行：`DriveListWidget.dropEvent` → `imageDropped(row, path)` → `_on_image_dropped()`：
  - 选中该行；
  - 只把图片挂到该盘；
  - 不自动写盘；
  - 状态栏提示“可继续裁剪后应用”。
- 空白区/非支持格式：忽略，不改变当前状态。

### 8.3 预览：QThreadPool + generation

```text
_schedule_previews()  # 30ms 防抖
  -> _start_async_preview()
       _preview_gen += 1
       复制 source_pil / NormalizedCrop / frozen RenderStyle
       QThreadPool -> PreviewTask
         render_icon_pil(..., 512)
         resize_rgba(..., 176)
         pil_to_qimage()    # 只生成 QImage
       信号回主线程
  -> _on_preview_ready(gen_id, QImage)
       gen_id != _preview_gen ? 丢弃
       主线程 QPixmap.fromImage() -> preview_256
```

- `_update_previews()` 保留同步入口，首次载入/直接测试可用，同时递增 generation 使在途旧帧作废。
- worker 绝不创建 `QPixmap`。

### 8.4 应用：策略前置 + QThread I/O

```text
_apply_icon()
  -> _save_crop_state()
  -> targets = SessionStore.selected_drives() 或当前盘
  -> 主线程逐个：
       root 存在 / identity / DrivePolicy
       READONLY -> 拒绝并保留草稿
       SYSTEM/BOOT_PE -> 二次确认（默认 No）
       取 DriveDraft；复制 PIL、NormalizedCrop、RenderStyle
  -> IOWorker(QThread)
       逐盘 IconWriter.write_drive()
       进度信号
       成功后 refresh_shell(..., rebuild_cache=False)
       所有成功盘完成后 run_ie4uinit() 一次
  -> 主线程：
       只 pop 成功盘草稿
       刷新列表/预览
       汇总结果
```

- 失败盘保留草稿；成功盘清理。
- 执行期间禁用应用/导出/恢复/改名/磁盘列表/管理员重启，状态栏显示进度。
- 取消标记在磁盘之间生效；当前单盘事务必须完整结束。

### 8.5 `IconWriter` 两阶段事务

```text
write_drive(entry, base_pil, style, ...)
  Phase 1: Pre-flight & Staging
    root / write access / is_volume_readonly / serial
    清临时/历史冲突属性
    第三方 autorun -> autorun_backup_YYYYmmdd_HHMMSS.inf
    保存旧 ico/inf/legacy -> .<pid>.txn_bak
    写 drive_icon.ico.<pid>.tmp（7 层校验）
    写 autorun.inf.<pid>.tmp（UTF-16）
  Phase 2: Commit + Undo Log
    os.replace(tmp_ico, ico)
    os.replace(tmp_inf, inf)
    固定盘且勾选 -> 注册表
    失败 -> 按 registry -> inf -> ico 逆序恢复
    finally 清理 tmp / txn_bak
    成功后加隐藏+系统属性
```

- 非管理员写注册表 `PermissionError` → `未写入（需要管理员权限）`，不使整个写盘事务失败。
- 刷新 Shell 异常不反向回滚已提交文件。
- `_replace_file()` 是可替换钩子，供测试注入“写完 ico 后 autorun 替换失败”。

### 8.6 恢复 / 导出

- `restore_drive()`：
  - 校验只读/identity；
  - 只删除带本工具 marker 的 autorun；
  - 尽量还原最新第三方 `autorun_backup_*.inf`；
  - 清理 `drive_icon.ico` / `.drive_icon.ico` / `drive_icon_prev.ico`；
  - 删除注册表项；
  - worker 刷新 Shell 并 `run_ie4uinit()`。
- `export_folder()`：
  - 有裁剪：生成 `icon.ico` + 7 张 PNG；
  - 无裁剪：复制当前有效 ICO 并导出各层 PNG；
  - 输出始终位于 `<选择目录>\driveicon_<盘符>\`。

### 8.7 热插拔 / 关闭

- `nativeEvent` 解析 `WM_DEVICECHANGE`，`wParam` 为 `DBT_DEVICEARRIVAL` / `DBT_DEVICEREMOVECOMPLETE` / `DBT_DEVNODES_CHANGED` 时启动 350ms 单次防抖。
- I/O 忙碌时置位 `_pending_hotplug_refresh`，任务完成后再刷新。
- `closeEvent`：
  - 停止预览/热插拔定时器；
  - `_preview_gen += 1` 作废旧帧；
  - 活动 I/O 设置 cancel 标记；
  - `wait_for_tasks(15000)` 等待 QThread + QThreadPool；
  - 成功则保存 QSettings 并关闭；超时则 `event.ignore()`，不销毁运行中的线程；
  - 关闭期间结果汇总弹窗被抑制。

---

## 9. 图像算法

### 9.1 形状与描边

- `shape_mask()` 支持 `int` 或 `(w,h)`，4x 超采样后 LANCZOS 缩回。
- `apply_shape_mask()` 将原 Alpha 与蒙版**相乘**，保留透明 PNG 的透明区域。
- `apply_stroke()` 沿形状内轮廓画色带，支持 RGBA 描边。
- 小尺寸 16/24/32 不画阴影，避免发糊。

### 9.2 阴影与合成

- 阴影：方位角、距离、不透明度、模糊；默认按短边 6% 留边。
- `compose_frame()` 负责 resize、蒙版、描边、居中 paste、阴影；输出 RGBA。
- 小图阴影和固定 6% 兼容行为由 `dynamic_shadow` 参数覆盖；回归测试保留旧锚点。

### 9.3 七层 ICO

- `ICO_SIZES = 16,24,32,48,64,128,256`。
- 每层独立重采样、独立蒙版、独立描边/阴影；非正方形按宽高比生成。
- 手工拼 ICONDIR + ICONDIRENTRY + PNG payload；256 目录项宽高写 0。
- `save_multi_size_ico()` 写完后用 Pillow 重新打开并校验层数为 7。

---

## 10. Windows 集成

### 10.1 Win32 API（纯 ctypes）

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

所有函数声明显式设置 `argtypes` / `restype`；只读卷使用 `FILE_READ_ONLY_VOLUME = 0x00080000`。

### 10.2 autorun.inf

- 文件名 `autorun.inf`；UTF-16 LE + BOM。
- 头部 marker：`; Generated by DriveIcon Studio - do not edit`。
- 读取兼容 UTF-16 BOM / UTF-16LE 无 BOM / UTF-16BE / UTF-8 BOM / UTF-8 / GBK / latin1。
- 只有 marker 属于本工具时才覆盖/删除；第三方文件先备份。

### 10.3 注册表

- 路径：`HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\DriveIcons\<盘符>\DefaultIcon`
- 只对 `DRIVE_FIXED` 写；可移动盘跳过。
- 恢复时先删 `DefaultIcon`，再尝试删空盘符键；有别的子键则保留。

### 10.4 Shell 刷新

`refresh_shell(letter, rebuild_cache=True)` 发送 `ASSOCCHANGED` / `MEDIAINSERTED` / `UPDATEDIR` / `UPDATEITEM`，可选 `ie4uinit -show`。
批量应用每个成功盘 `rebuild_cache=False`，最后只跑一次 `ie4uinit`。

---

## 11. 测试体系与质量

### 11.1 当前基线

| 文件 | 结果 | 说明 |
|---|---|---|
| `src/smoke_test.py` | **172 / 172** | 主路径、Alpha、7 层 ICO、autorun、预览、交互、阴影、主题 |
| `src/regression_test.py` | **368 / 368** | 回归 + 架构重构 + 第 12 步跨盘工程/多屏/预设/高分屏 |
| `tests/test_all.py` + pytest | **2 / 2** | 子进程串联两套脚本并断言 0 failed |

### 11.2 第 4/5/6/7/8/9 步新增重点

- `IconWriter` 事务失败补偿：
  - 旧 ICO + 第三方 autorun 字节精确还原；
  - 无旧文件时清理新 ICO/autorun；
  - 无 `.tmp` / `.txn_bak` / 本轮第三方备份残留。
- 真实 `QThread` 异步应用：
  - 忙碌期按钮锁定；
  - `wait_for_tasks()` 等待；
  - 正常盘成功清理草稿，只读盘失败保留草稿。
- 预览 generation：旧帧丢弃，最新帧更新；真实 QThreadPool 任务。
- `WM_DEVICECHANGE`：防抖、自动刷新、忙碌延后、非法指针不崩溃。
- 真实 `QDropEvent`：
  - 有效行只挂图并选中，不自动写盘；
  - 空白区/非图片文件忽略，不破坏状态。
- `ScreenColorPicker` / `ColorPickerDialog`：
  - 合成屏幕截图；
  - 移动实时预览；
  - 右键/Esc 取消；
  - 左键/Enter 确认；
  - 主对话框取消恢复原描边色。
- `closeEvent`：
  - 停止定时器、作废 generation；
  - 等待 I/O 与预览池；
  - 无活跃线程、无崩溃。

第 6 步新增重点：

- **忙碌期 UI 互斥**：I/O 期间 `btn_refresh` / `btn_pick` / `btn_reset_crop` / `btn_cancel` 全部禁用；`_refresh_drives()` / `_cancel_edit()` / `_pick_image()` / `_reset_crop_clicked()` 入口守卫；任务结束后按 `cropper.has_image()` 精确恢复。
- **热插拔多选保护**：`_refresh_drives(only_if_changed=True)` 用 `(identity,label,free,total,type,custom)` 签名比对，无变化直接跳过重建；重建时恢复原多选。
- **切盘同步 `chk_lock`**：`_restore_crop_state()` 在 `blockSignals` 下同步复选框与画布锁定态。
- **`IconWriter` 属性边角**：commit 前只清目标自身属性；记录 `ico_hidden` / `inf_hidden`，早期失败不丢 `autorun.inf` 的隐藏+系统属性；移除无用 legacy 备份。
- **滚轮零变形**：`wheelEvent()` 同步 `_norm_crop.zoom` 后 `_project_norm_to_crop()`，0.4x↔1.0x 往返归一化框不变。
- **PE 识别补强**：`EFI\BOOT` 纳入引导特征；第三方 autorun 探测传入真实盘符。

第 7 步真机升级重点：

- **顶部精简 + 卡片**：移除标题旁作者徽章；页脚/窗口标题保留品牌；header 放入 `Card` 容器。
- **高清一次降采样**：`render_cropped_pil(out_size=None)` 直接取原图裁剪像素，写盘/导出 PNG 直接以高清基图生成 7 层。
- **风格预设**：`presets.py` 持久化到 `%LOCALAPPDATA%\DriveIconStudio\presets.json`；内置默认 + 自定义保存/覆盖确认/删除保护。
- **不透明吸管**：移除 `WA_TranslucentBackground`，全屏截图铺底，`grabMouse`/`grabKeyboard`，快速甩动不穿透。
- **多选汇总**：`lbl_usage`、多选容量/已挂图/风险汇总；多选时禁用改名，单选恢复。
- **自定义导出**：`ExportDialog` 选目录 + 文件夹名，Windows 非法字符校验。
- **Alt+滚轮/平移**：`_pan` 纳入状态，Alt 以光标为锚点缩放，右键拖拽平移，`NormalizedCrop` 零变形。
- **UIPI 拖放**：纯 ctypes `RevokeDragDrop` / `DragAcceptFiles` / `WM_DROPFILES` 白名单；管理员下资源管理器拖图可用；非管理员和 Qt 原生拖放保留。
- **滚动体验**：磁盘列表 `ScrollPerPixel`（步长 14），右侧卡片 316px + 右边距 18px。

第 8 步真机打磨重点：

- **紧凑预设按钮**：`CompactBtn` QSS（`padding: 5px 10px; min-width: 44px`），保存/删除不截断。
- **标题去作者 + 头部版本号**：窗口标题 `APP_NAME vX`；header 卡片新增 `#Title` 字体的 `v2.15.3` 标签；页脚作者保留。
- **两行提示栏**：显式 `\n`，1200×720 下每行实测宽度 < 可用宽度，无第三行。
- **`Alt+滚轮` 真机修复**：Windows Qt 把 Alt+垂直滚轮折成水平角增量（x=±120, y=0），`wheelEvent` 现在回退 `angleDelta().x()` 与 `pixelDelta()`。
- **主题化弹窗**：`dialogs.py` 提供 `StyledMessageDialog` / `StyledInputDialog`；检测到 `QMessageBox.*` / `QInputDialog.getText` 被打桩时自动走测试桩，真机走主题化 UI。
- **关闭未保存提醒**：`_collect_unsaved_changes()` 汇总未应用草稿与未提交卷标；真机默认开启，`offscreen` 默认关闭。
- **绿色便携**：`app_storage_dir()` 打包时取 EXE 同级、源码时可用 `DRIVEICON_DATA_DIR` 覆盖、不可写才回退；预设 `DriveIconStudio_presets.json`、设置 `DriveIconStudio.ini`（`QSettings.IniFormat`，不再写 HKCU 注册表）、日志 `DriveIconStudio.log` 全部落入该目录。
- **`Ctrl+V` 贴图**：焦点在 `QLineEdit` 时让出按键；剪贴板位图优先，其次图片文件 URL；`_io_busy` 拒绝。
- **阴影边距按比例**：`needed = (dist + blur*2 + 2) * scale_ref/256`，64px 不再过度缩窄；256px 行为不变。
- **`_io_busy` 全入口复核**：`dragEnterEvent` / `dropEvent` / `WM_DROPFILES` / `Ctrl+V` / `_load_image` 全部拦截。

第 9 步工程快照重点：

- **预设两行布局**：第一行「预设 + 保存 + 删除」，第二行下拉框独占；按钮完整落在右卡片内。
- **三行提示栏**：`裁剪 / 视图 / 快捷` 三组，1200×720 下逐行 QFontMetrics 校验不折行。
- **作者署名**：统一为 `ST2ange | 基米奈 大肥鱼`；页脚 `FooterBox` 透明、无右侧色块、高度限制在状态栏内。
- **`DriveProjectStore`**：`app_storage_dir()/DriveIconStudio_projects/<安全卷键>/`，内含无损 `source.png` 与 `project.json`；优先 identity 精确匹配，失败后按 serial 跨盘符匹配；损坏 JSON/缺图安全返回 None。
- **继续修改**：应用成功后自动保存本次 job 的原图、norm_crop、zoom、pan 与全部风格参数；预览态显示按钮，恢复后 100% 还原并可继续微调；恢复即写入草稿，受关闭未保存提醒保护。

第 10 步指纹防缓存重点：

- **`find_drive_icon_file(root)`**：优先 autorun 的 `Icon=` 声明（校验相对路径且必须真实存在），其次 `drive_icon_*.ico`（按修改时间倒序），最后 `drive_icon.ico` / `.drive_icon.ico`。
- **写入事务**：先在盘上生成 `drive_icon_stage.<pid>.tmp`，读取字节算 SHA-256 前 8 位；目标为 `drive_icon_<hash8>.ico`，`autorun.inf` 与注册表都指向该名字。
- **旧文件清理时机**：提交 ico + autorun + 注册表全部成功后才删除旧指纹/旧版图标；任何中途失败都会删除新指纹文件并还原 autorun，旧图标完整保留。
- **恢复默认**：清理 `drive_icon_*.ico`、`drive_icon.ico`、`.drive_icon.ico`、`drive_icon_prev.ico` 全部历史命名。

第 11 步 UI / DWM / 体验精修重点：

- **左栏卡片（`DriveRowDelegate`）**：行高 64px；左侧 32×32 圆角缩略图；第一行加粗 `E:  卷标` + `U盘`/`本地` + `有工程` 胶囊；第二行 `exFAT · 56.6 GB` + `已自定义`/`系统盘`/`PE/引导`/`只读` 胶囊；行底 3px 占用条（<85% 主题蓝、85–95% 橙、≥95% 红）与百分比小字。选中态统一白字 + 半透明白胶囊。
- **`UserRole` 元数据**：`{"thumb": QPixmap, "letter", "label", "title", "subtitle", "removable", "custom", "risk": RiskLevel, "usage_percent": float, "has_project": bool, "chips": [...], "row1_chips": [...], "row2_chips": [...]}`。缩略图在 `_refresh_drives()` 一次取好，`paint()` 内零磁盘 IO；`item.text()` 仍保留原文案，旧测试不受影响。
- **DWM 标题栏**：`win32_api.colorref()` 把 `#RRGGBB` 转 `0x00BBGGRR`（R/B 交换）；`apply_titlebar_theme(hwnd, dark, caption, text, border)` 依次设 `DWMWA_USE_IMMERSIVE_DARK_MODE=20`（失败回退 19）、`DWMWA_CAPTION_COLOR=35`、`DWMWA_TEXT_COLOR=36`、可选 `DWMWA_BORDER_COLOR=34`，全部 `try/except`，旧系统与 offscreen 安全返回 False。主窗口在 `_apply_theme()`、`showEvent()`、`changeEvent(ActivationChange/PaletteChange)` 调用；`StyledMessageDialog`/`StyledInputDialog`/`ExportDialog`/`ColorPickerDialog` 在 `showEvent()` 调用 `apply_dialog_titlebar()`，颜色取自父窗口主题。
- **后台工程快照**：`_apply_icon()` 的 job 携带 `zoom/pan/stroke_enabled/shadow_enabled/write_registry`；`IOWorker._run_apply()` 在 `write_drive()` 成功后直接 `DriveProjectStore.save_project(...)`，单盘快照失败仅 `logging.exception`，不影响已写入的图标事务；`_finish_apply()` 只刷新列表与按钮。
- **跨屏吸管**：`_collect_screens()` 遍历 `QGuiApplication.screens()`（测试假屏幕不在真实列表时退化为单屏）；每屏 `grabWindow(0)` 与 `geometry()` 配对保存，窗口覆盖所有屏幕的并集；`_sample()` 先 `mapToGlobal` 找所在屏幕，再按该屏逻辑几何把局部坐标映射到物理像素，天然兼容混合 DPI。
- **多选恢复默认**：`_restore_icon()` 取 `selected_drives()`（无多选回退当前盘），只读盘记入跳过原因，高危盘合并成一次确认；`IOWorker("restore", accepted, ...)` 逐盘 `restore_drive()` 后统一 `refresh_shell` + 一次 `run_ie4uinit()`；`_finish_restore()` 单盘保留原详单文案，多盘输出成功/失败/注册表拒绝汇总。
- **多选贴图提示**：`_multi_select_hint()` 在选中 ≥2 盘时返回说明，`_apply_loaded_qimage()` 与 `Ctrl+V` 路径在状态栏提示“已导入 X → 仅挂载到当前焦点盘 E:”。
- **预设微调联动**：`_preset_signature()` 归一化 12 个参数做全等比较；不匹配时下拉框追加只读项 `（当前已微调）`（不入 JSON）、`删除` 禁用、`保存` 可用；`_on_preset_selected()` 切到真实预设时自动移除临时项；`_apply_preset()` 用 `_preset_syncing` 抑制重入，恢复工程后能自动选中匹配预设。
- **日志释放**：`main()` 用 `try/finally` 包住 `app.exec()`，退出时 `logging.shutdown()`。

第 12 步收官修复重点：

- **跨盘符工程不倒退**：`folder_for()` 在有 serial 时固定返回 `serial_<serial>` 目录；`find_project()` 先把候选目录连同 `saved_at` 解析一次，serial 非空时按 `saved_at` 降序取最新，仅 serial 为空才退回 identity 精确匹配；`save_project()` 成功后调用 `_prune_serial_duplicates()` 删除同 serial 的旧盘符目录。`save_project()` 的 `.tmp` 清理放进 `finally`。
- **多屏放大镜**：`paintEvent()` 用 `_capture_at(self.mapToGlobal(self._pos))` 取当前屏幕的 `geom/image/local`，切片索引按 `local / (geom-1) * (image-1)` 计算，与 `_sample()` 完全一致。
- **预设同步补漏**：`_on_stroke_width_changed()` 末尾调用 `_on_preset_controls_changed()`；`_resume_drive_project()` 末尾调用 `_sync_preset_selection()`；删除 `MainWindow` 里被覆盖的前一个 `keyPressEvent` 死方法。
- **高分屏拖放**：`_handle_wm_dropfiles()` 用 `dpr = self.devicePixelRatioF() or 1.0` 把 `DragQueryPoint` 的物理像素换算为逻辑坐标后再 `mapFrom`。
- **失效导出目录**：`_export_ico()` 仅在 `_last_export_dir` 存在且 `os.path.isdir()` 为真时使用，否则回退桌面/家目录。
- **容量不截断**：`row1_chips` = 类型 + `有工程`；`row2_chips` = 状态/风险。delegate 先测出副标题完整宽度，按“容量必须完整显示”倒推可保留的胶囊数量，多余胶囊直接不画，`subtitle` 不再走 `elidedText`。
- **注册表回滚**：`_undo()` 改为 `if undo.get("registry_written"):`，`_restore_registry_state(letter, None)` 负责删除本轮新建的 `DefaultIcon`。

v2.15.2 本地盘图标不显示修复（重要）：

- **现象**：Win11 24H2（本机 26100.3194）上，本地固定盘应用后资源管理器仍显示系统默认盘图标；F5、`ie4uinit -show`、清空 `iconcache_*.db` + `IconCache.db`、重启 Explorer 均无效。
- **根因**：该版本 Shell 对本地盘的**新图标文件名**会缓存一次解析失败，之后即使文件正确也不再重读。实测同一份 ICO 字节改为旧文件名 `drive_icon.ico` 或任意新文件名后立即正常；只有追溯到曾被缓存的失败路径才持续失败。U 盘不受影响，因为 `autorun.inf` 在每次插入时重新枚举。
- **修复**：`IconWriter.write_drive()` 增加 `use_hash_name = entry.drive_type != DRIVE_FIXED`；本地盘目标名为 `ICON_FILENAME`（稳定 `drive_icon.ico`），可移动盘继续用 `drive_icon_<hash8>.ico`。跨电脑防缓存能力仅对 U 盘有意义，因此不受影响。
- **兼容**：`_remove_stale_icons()` 会在提交成功后清掉旧指纹文件；`find_drive_icon_file()` 仍优先解析 autorun 声明，其次最新指纹，最后 `drive_icon.ico` / `.drive_icon.ico`。
- **验证**：本地盘连续两次应用得到同一路径且盘上只保留一个 ico；回归测试 `本地盘图标使用稳定文件名` / `本地盘换图后文件名不变` / `本地盘盘上只保留一个 ico` / `本地盘 autorun 指向稳定文件名`。
- **诊断工具**：`IShellItemImageFactory::GetImage` 可直接取 Explorer 视图实际使用的图标位图，比 `SHGetFileInfoW` 更接近真实显示，用于区分「自定义」与「默认灰盘」。

### 11.3 测试安全

- `QT_QPA_PLATFORM=offscreen`。
- 所有盘符使用临时目录/假盘符；`win32.scan_drives`、`is_volume_readonly`、`refresh_shell`、`run_ie4uinit`、注册表方法均打桩。
- 真实 C:/F:/HKLM 禁止写入。
- 测试结果 JSON：`%TEMP%\driveicon_regression_results.json`。

### 11.4 仍然存在的盲区

- **PE 启发式识别**：`bootmgr` / `EFI\Microsoft\Boot` / `Sources\boot.wim` / `BOOT\BCD` 或小 FAT/FAT32 + EFI；可能对小容量 EFI/FAT 数据盘误报，也可能漏掉非典型引导布局。
- **屏幕吸管**：静态截图（打开瞬间），不是持续抓屏；已支持多屏合成与混合 DPI，但安全桌面/UAC 提权桌面无法抓取。
- **DWM 标题栏**：仅 Windows 11 22000+ 生效；Windows 10 上 `DWMWA_CAPTION_COLOR` 返回非 0 时静默跳过，标题栏保持系统色。未做 `DwmExtendFrameIntoClientArea` 自绘方案。
- **左栏缩略图**：刷新时一次性对每个盘读 256px ICO 再缩放到 32px；盘符较多时刷新成本随盘数线性增长（已实测可接受，未做异步缩略图池）。
- **注册表事务**：旧值补偿只在能读取到旧状态时尝试；测试中注册表调用全部打桩，真实 HKLM 回滚未做破坏性验证。
- **取消粒度**：只在磁盘之间取消，单盘事务不会中途撕裂。
- **草稿持久化**：图片/裁剪只存在内存，关闭程序不保存。
- **关闭超时**：15 秒内未完成则忽略关闭请求，不强制杀线程。
- **`main` 门面 monkeypatch**：`main.xxx` 是 re-export 别名；测试应 patch `driveicon.win32_api` 或实际方法，不能只 patch 别名。

---

## 12. 构建与发布

### 12.1 版本声明

- `src/driveicon/constants.py __version__ = "2.15.3"`
- `src/version_info.txt`：`filevers=(2, 15, 3, 0)`、`prodvers=(2, 15, 3, 0)`、`FileVersion/ProductVersion = 2.15.3`
- README / 窗口标题同步 2.15.3。
- 不擅自升版本，避免破坏既有版本断言。

### 12.2 发布流水线

`build.py` 负责：

1. 版本一致性；
2. 资源完整性；
3. smoke + regression + pytest 测试门禁；
4. PyInstaller `--uac-admin` 打包；
5. 读取 EXE 版本资源；
6. 输出大小 / SHA-256；
7. 清理构建和测试缓存。

当前产物：

```text
ST2DriveIcon.exe
55,183,441 B
2.15.3
SHA-256 0EFD95662244A7EE380EF3F823FFD46666529DAA4BC88E70ED85E2B7A94A7B36
```

### 12.3 源码哈希

```text
src/main.py                         5C598F31562F366FA95B1E2D9C4531BFFCC65AC8463067601AE8FF51F912DE90
src/driveicon/ui/main_window.py     178A55B0DF46FC273DE621FD20CF828AD795B64E1E00277022F3F3B13BA0D5A5
src/driveicon/projects.py           D3E96FF21B614EF09489997D2388A3AA0CDD14D8CA11187728189A31C718A7EE
src/driveicon/ui/cropper.py         6526D36490B40AC6719578FA6A67584C8C1DD9C93F87DF8964905C1319527621
src/driveicon/ui/theme.py           8015E5EAA856BE8BCF2E8F9BBD856B82E8F05440CB9F96BC44BAC3C914E8455D
src/driveicon/constants.py          E4EABF108298F65E15876B33EAD4D5FD633CB682F9D9E7C27C063138755ED1AC
src/driveicon/imaging.py            FDD95E097DCA5947816A59DB78DCCB92730ECB36807A5FD2D1B020AAACE80BF7
src/driveicon/ui/dialogs.py         2FD7A3076EE8B7DA04DCFFDE49FDBF6C2D24319B94EF4D0E239FBC2901EFA41C
src/driveicon/presets.py            AE761624A19CEFB0D261D5BD7A3753C2F601E80FF198B90D1D68A5AC5BDE3FF4
src/driveicon/ui/color_picker.py    1021A240BFD79AEAF359C51DF6D841B3A2308AAB23E5538E45BFE7AE8C96CCDD
src/driveicon/ui/export_dialog.py   3FC58BBD8085AA78C55631C8EBE8EED7915BA68B2362784E724F9EDA29619357
src/driveicon/win32_api.py          F8B9AFF91063F3FF593DB0F695F94CD7536D211D420BF203B1106AD819991777
src/driveicon/writer.py             F8903D8756965E837C0250D14D38E57680610F8D28E42A34D0312BDAF5F06E64
src/driveicon/session.py            37C9E8D9D8EFB0EB4924EE1509E4553A91628F817A92537973F251465FF59C08
src/smoke_test.py                   E0DE3B76CC5C16BADF339666524688D5B999F9B902C59A65327FF0B560DAEE0F
src/regression_test.py              9EC3358A9E44718C3222B93B1BADD803B3C6C04FB55DBA300475C407605D161A
src/driveicon/qt_compat.py          C68BDF8072FDC29C913B6A247DED67EA597C18A917B255D509C30221E5C87E2F
src/driveicon/ui/widgets.py         E0894D695A6CD28F69CAD44E4F80F8BBD94E9F7D2BDAE327BC091CD5C7987D0D
build.py                            0499C12050F0251156AFB5D2C13A661F7228708B66A297CEB746C669BB38884E
tests/test_all.py                   141F3F56CE9AC4976B24CE4134FF70465A9F6DA266E8C5804F6C3AE274D4EA83
pytest.ini                          6A96BA0E2D5A8296FB90F474DA9D2F0173D3E41EBA18965513F711104155F913
```

> 修改源码后，上述源码哈希和 EXE SHA-256 会变化；以 `build.py` 的最新输出为准。

---

## 13. 已知风险 / 技术债

### 13.1 已解决（历史痛点）

- 单文件 4.2k 行 → 分层包。
- `_render_crop_state` 临时篡改共享 cropper → 纯函数 + NormalizedCrop。
- UI 线程同步预览/写盘 → QThreadPool + QThread。
- 没有系统盘/PE/只读保护 → `DrivePolicy`。
- 没有写入事务 → `IconWriter` staging/commit/undo。
- 没有热插拔/关闭线程收尾 → `WM_DEVICECHANGE` + `closeEvent`。
- 没有 pytest/自动构建 → `tests/test_all.py` + `pytest.ini` + `build.py`。
- 忙碌期可点刷新/取消/选图 → 统一 `_io_busy` 互斥 + 入口守卫。
- 热插拔反复重建列表打断多选 → 签名比对 + 多选恢复。
- 滚轮触底撑大归一化框 → `_norm_crop.zoom` 同步 + 重投影。

### 13.2 保留的真实边界

1. **PE 启发式**：无法 100% 区分 PE 启动盘与小容量 EFI/FAT 数据盘；已补 `EFI\BOOT` 覆盖大容量通用 UEFI/Ventoy，仍需用户看风险标签二次确认。
2. **吸管静态截屏**：不是持续实时抓屏，跨屏/DPI 有限。
3. **注册表补偿**：只记录旧值并尝试恢复；非管理员权限失败按非致命处理。
4. **关闭等待超时**：15 秒未完成则取消关闭，不强制终止，避免撕裂写盘。
5. **草稿不持久化**：程序退出丢失未保存的图片/裁剪。
6. **主入口兼容 re-export**：旧调用可继续 import `main`，但 monkeypatch 必须打到包模块。
7. **`DraftStateMap` / `_crop_states` legacy 视图**：保留兼容，不是新代码推荐接口。
8. **PyInstaller 单文件启动器双进程**：任务管理器出现两个同名进程是正常现象。
9. **构建环境双 Qt 绑定**：PyInstaller 排除 PyQt6，避免双绑定收集失败。
10. **UIPI 拖放依赖 Windows 消息过滤器**：仅在管理员模式启用；极少数安全软件可能拦截 `ChangeWindowMessageFilterEx`，此时 Qt 原生拖放在非管理员下仍可用。
11. **预设文件是本机用户数据**：`app_storage_dir()/DriveIconStudio_presets.json`；文件损坏时自动忽略自定义预设并回退内置默认。放在 U 盘时盘符变化不影响，因为每次启动都按 `sys.executable` 重新解析。
12. **便携目录只读回退**：EXE 所在目录不可写（如只读 U 盘、受控目录）时，预设/INI/日志自动落到 `%LOCALAPPDATA%\DriveIconStudio`；此时不再是纯绿色。
13. **主题化对话框依赖打桩检测**：`dialogs.py` 通过比较 `QMessageBox.*` 与导入时保存的原始方法判断是否被测试替换；若第三方代码在运行时替换这些静态方法，会退化为测试桩路径。

---

## 14. 产品决策与约束

- 每盘图片/裁剪独立；形状/弧度/描边/阴影/颜色全局同步到所有选中盘。
- 拖图到磁盘行只挂图 + 选中，不自动写盘。
- 透明度 = 描边颜色的 A 通道，使用长条。
- 方向键每次 1px，Shift 10px。
- NORMAL 盘应用不再额外确认；SYSTEM/BOOT_PE 必须二次确认（默认 No）；READONLY 硬拒绝并保留草稿。
- 已移除功能不得加回：圆角预设、刷新图标缓存按钮、批量应用按钮、上一版图标回滚按钮。
- 禁止 `pywin32`；Win32 全部纯 ctypes。
- 测试/构建绝不写真实 C:/F:/HKLM；使用临时目录、假盘符和 stub。
- PySide6 优先 / PyQt6 回退；单文件资源路径机制保持。

---

## 15. 关键函数 / 文件索引

| 需求 | 位置 |
|---|---|
| 磁盘扫描/卷信息/Shell | `src/driveicon/win32_api.py` |
| 7 层 ICO / 蒙版 / 描边 / 阴影 | `src/driveicon/imaging.py` |
| 归一化裁剪 | `src/driveicon/models.py`、`ui/cropper.py` |
| 每盘草稿/选择状态 | `src/driveicon/session.py` |
| 系统盘/PE/只读策略 | `src/driveicon/policy.py` |
| 两阶段写盘/恢复/导出 | `src/driveicon/writer.py` |
| UI 编排/异步/热插拔/关闭 | `src/driveicon/ui/main_window.py` |
| 取色器 | `src/driveicon/ui/color_picker.py` |
| 行拖放/预览控件 | `src/driveicon/ui/widgets.py` |
| Qt 兼容 | `src/driveicon/qt_compat.py` |
| 启动入口 | `src/main.py` |
| 自动构建 | `build.py` |
| pytest 门面 | `tests/test_all.py`、`pytest.ini` |

---

## 16. 交接结论

- 项目已经可用，主路径是“选盘 → 导入 → 裁剪/样式 → 应用/导出/恢复”。
- 当前架构重点已从“能不能用”转为“安全边界、事务、异步生命周期和测试可重复性”。
- 新增功能前先确认：是否触碰系统/PE/只读盘？是否破坏每盘独立图片语义？是否绕过 `IconWriter` 事务？是否在 worker 里碰 UI/QPixmap？
- 不要以 README/BUG_REPORT 的旧行号或旧测试数修改代码；以当前 `src/**`、`pytest`/两套测试和 `build.py` 为准。




















