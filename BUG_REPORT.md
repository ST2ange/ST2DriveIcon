# DriveIcon Studio · 代码审查与缺陷清单

- 审查对象：`src/main.py`（审查时 v2.11.0，3335 行；已修复并新增到 v2.13.0）、`src/smoke_test.py`、`src/make_icon.py`、`DriveIconStudio.exe`
- 审查方式：
  1. 静态走读 + `ruff` 静态检查（118 条，含未使用变量 `btn_export_tip`）
  2. 纯 Pillow 行为实测（蒙版 / 阴影 / ICO）
  3. 无头 Qt（`QT_QPA_PLATFORM=offscreen`，PySide6 6.12.1）交互测试 + 截图
  4. 原 `smoke_test.py` 打桩后完整运行（169 项全过，说明现有测试覆盖不到下列问题）
- 状态：`已确认` 均在本机实测或由明确代码路径确认；`待验证` 无
- 更新：2026-12-04

---

## 一、P0 · 功能失效 / 数据与安全

### BUG-001 「导出 .ico 文件」按钮是死的
- 位置：`main.py:2286-2289`、`main.py:3076`
- 现象：按钮创建后没有 `clicked.connect(self._export_ico)`；`btn_export_tip` 也只赋值、没 `setToolTip`。点击无任何反应。
- 证据：无头点击 `win.btn_export.click()`，临时目录不生成文件，`QFileDialog`/`QMessageBox` 调用次数均为 0；`smoke_test.py:211/724` 直接调用 `win._export_ico()`，绕过了按钮。
- 修法：补连接和 tooltip；测试改成 `.click()`。

### BUG-002 「恢复默认图标」后仍停在裁剪界面，暂存裁剪也被写回
- 位置：`main.py:3175-3244`，核心 `3228-3231`
- 现象：`_restore_icon` 先 `_crop_states.pop()`，随后 `_refresh_drives()` 里 `drive_list.clear()` 触发 `currentRowChanged(-1)` → `_on_drive_selected(-1)` → `_save_crop_state()` 把裁剪态又存回去；重新选中后 `_restore_crop_state()` 又恢复裁剪页。函数结尾没有 `_show_drive_preview()`。
- 证据：实测恢复后 `cropper.has_image() == True`、`_crop_states["Q"]` 仍存在；`_refresh_drives` 期间信号序列确认为 `[-1, 0]`。
- 修法：刷新后显式 `self._show_drive_preview(d)`；pop 放到刷新之后；或让 `_show_drive_preview` 负责清该盘状态。

### BUG-003 透明 PNG 的原有 Alpha 被形状蒙版覆盖
- 位置：`main.py:692-704`（`out.putalpha(mask)` 在 703）、`main.py:729`（`art.putalpha(inner_mask)`）
- 现象：圆角/圆形模式下，源图透明区域在形状内部被填成不透明（通常变黑）。描边路径同样。
- 证据：Pillow 实测，源 `(20,20)` alpha=0，经 `apply_shape_mask(SHAPE_CIRCLE)` 后 alpha=255。
- 修法：`out.putalpha(ImageChops.multiply(img.getchannel("A"), mask))`；描边同理。

### BUG-004 阴影被画布裁光，方形图标完全看不到阴影
- 位置：`main.py:125`（`SHADOW_MARGIN=0.0`）、`main.py:581-583`、`main.py:598-602`
- 现象：`margin = max(1, min(0, ...))` 恒等于 1，图标 254/256；阴影没有位移/模糊空间，方形图标没有透明区可露出阴影。使用说明“阴影不会被画布边缘切掉”已不成立。
- 证据：256×256 方形实测，有/无阴影只差 1020 个像素（就是 1px 边框）；距离 40 / 模糊 24 仍是 1020。圆形模式下阴影只出现在四个透明角。
- 修法：按 `距离 + 模糊` 留边距并设上限（如 8%~12%），或恢复固定留白并同步文档。

### BUG-005 「恢复默认」后再「回滚图标」得到不生效的图标
- 位置：`main.py:3046-3074`（回滚只复制 ico）、`main.py:3192-3218`（恢复删除 autorun/注册表）
- 现象：恢复默认会删 `drive_icon.ico`、`autorun.inf` 和注册表项，但保留 `drive_icon_prev.ico`；之后回滚只把备份复制成 ico，不重建 autorun/注册表 → 文件在、配置没了，盘符仍默认图标。
- 证据：实测回滚后 `ico=True`、`inf=False`，状态为「图标未生效」。
- 修法：回滚时重建 autorun.inf（按当前卷标）并写注册表；或恢复默认时删备份、置灰回滚。

### BUG-006 改变窗口大小会改变裁剪框覆盖的图像区域
- 位置：`main.py:1032-1047`，核心 `1041-1045` 的 `self._crop.x() % max(1.0, rect.width())`
- 现象：`_crop` 存控件坐标，窗口缩放后 `_image_rect()` 变了，取模重定位导致位置和覆盖范围都变。
- 证据：600×600 → 900×600，同一裁剪框的图像坐标从 `(249, 99, 702, 702)` 变成 `(212.1, 212.1, 526.5, 526.5)`，最大偏移 175.5px。
- 修法：裁剪框以图像坐标保存，resize 时按新 scale 重映射；不要取模。

### BUG-007 卷标换行可注入 `autorun.inf`；校验未过滤控制字符
- 位置：`main.py:325-338`、`main.py:2900-2903`、`main.py:362-368`
- 现象：`validate_label` 只拦 `\/:*?"<>|`，允许 `\r\n`、`\t`。写入 `Label={label}` 时换行会变成额外一行；`update_autorun_label` 同样。恶意/异常卷标可在 autorun 中注入 `open=calc.exe`。
- 证据：
  - `validate_label("A\nopen=evil.exe","NTFS")` 返回 `None`。
  - `update_autorun_label` 写入后文件出现 `Label=GOOD` + `open=calc.exe`。
  - 走真实 `_apply_icon` 路径（已有卷标含换行）同样写入注入行。
  - 走真实 `_rename_drive` 路径（stub SetVolumeLabel）同样写入。
- 修法：`validate_label` 拒绝 `ord(ch) < 32` 和 `\x7f`；写 autorun 前再次清洗换行。

### BUG-008 左栏详情用 RichText 直接拼卷标，会解析 HTML
- 位置：`main.py:2403-2413`
- 现象：卷标 `<b>EVIL</b><br>line` 原样进入 `lbl_drive_info` 的 RichText，被当 HTML 渲染（加粗/换行）。可伪造状态文字。
- 证据：实测 `lbl_drive_info.text()` 中保留原始 `<b>EVIL</b><br>line`。
- 修法：`html.escape(label)` 后再拼。

---

## 二、P1 · 布局 / 交互 / 文案

### BUG-009 形状栏圆角滑块被卡片裁切
- 位置：`main.py:2146-2157`（圆角标签 + 160px 固定宽滑块）、`main.py:2085/2318`（左右栏固定 308/300）
- 现象：默认 1180 宽时滑块右边缘超出中间卡片 33px；980 宽时超出 106px（160px 滑块只剩约 54px 可见）。
- 证据：1180×760：slider right=877，card right=844；980×640：slider right=750，card right=644（截图可见滑块被切断）。Windows 平台真实中文字体下 1180×760 为 slider right=872 / card right=844（溢出 28px），980×640 为 750 / 644。
- 修法：滑块改成 `setMinimumWidth` + 可收缩；或形状栏响应式换行；或加宽默认窗口。

### BUG-010 最小窗口尺寸下布局崩坏
- 位置：`main.py:1946`（`setMinimumSize(980, 640)`）、`main.py:808`（cropper 最小 420×420）、`main.py:2185-2192`（提示栏）
- 现象：
  - 980×640：中间卡片仅 304px，cropper 仍为 420×420，横向被裁；提示栏 top=444，而 cropper bottom=550，重叠 106px；右栏「导出/恢复/刷新缓存/批量/回滚」全部在视口外（需滚动 150px）。
  - 1234×704（`minimumSizeHint`）：提示栏仍与 cropper 重叠约 16px；右栏刷新/批量/回滚不可见。
  - 1180×760：cropper 正常，但右栏 scroll max=30，批量/回滚被截在下面。
- 补充（Windows 平台真实中文字体）：1180×760 提示文本宽 684px、可用 448px（自动换行 2 行）；980×640 可用仅 252px，提示栏换成多行后进一步挤压中间区，顶部“选择图片/重置裁剪/取消编辑”“裁剪形状/圆角预设”等被截；`btn_apply` 的 top/bottom=492/529，而视口高度 523，底部被裁 6px。截图见 `review_screenshots/ui_980x640_real_font_before_fix.png`。
- 修法：最小尺寸提到约 1240×740；或提示栏/形状栏压缩、cropper 最小尺寸自适应、右栏主操作固定在卡片底部。
- 证据截图：`review_screenshots/ui_980x640_real_font_before_fix.png`、`review_screenshots/ui_1180x760_real_font_before_fix.png`、`review_screenshots/ui_light_1180x760_real_font_before_fix.png`（修复前）；修复后见 `review_screenshots/ui_1200x720_real_font_fixed.png`、`ui_1200x760_real_font_fixed.png`。

### BUG-011 键盘 1/2/3 切形状时按钮选中态不同步
- 位置：`main.py:1432-1441` → `main.py:2602-2607`
- 现象：按 1 后形状变为方形、右栏标签更新，但顶部「圆形」按钮仍高亮。
- 证据：实测 shape=square，checked={'square':False,'rounded':False,'circle':True}。
- 修法：`_on_shape_changed` 内同步 `setChecked(True)`。

### BUG-012 滚轮缩放时裁剪内容漂移
- 位置：`main.py:1445-1483`，锚点在 1459-1467
- 现象：图像按控件中心缩放，裁剪框按自身中心/光标缩放，锚点不一致。
- 证据：非居中裁剪滚轮放大一次，图像坐标从 `(0, 0, 421.2, 421.2)` 变为 `(35.4, 21.8, 421.2, 421.2)`，漂移 35.4px。
- 修法：裁剪框与图像围绕同一锚点（控件中心）缩放，或按图像坐标换算。

### BUG-013 快捷键只在裁剪画布有焦点时生效
- 位置：`main.py:1418-1443`
- 现象：`1/2/3`、`Enter`、`Esc` 都写在 `ImageCropper.keyPressEvent`；焦点在磁盘名称输入框时按 1 会输入字符，不会切形状。
- 证据：实测焦点在 `edit_label` 时按 1，shape 保持 rounded，输入框内容变为 `'1'`。
- 修法：用 MainWindow 级 `QShortcut`。

### BUG-014 无可用磁盘时 UI 状态大量残留
- 位置：`main.py:2338-2344`（空列表直接 return）、`main.py:2363-2372`（row<0 分支）
- 现象：拔掉唯一 U 盘后刷新：`usage_bar` 保留上一次 600、`preview_256` 仍是旧图、`btn_apply` 仍可点、形状按钮仍可用。
- 证据：空盘刷新后 usage=600、preview 非空、apply=True、shapeEnabled=True（`_current` 已为 None，点应用只会弹“未选择磁盘”）。
- 修法：统一复位函数：usage=0、preview.clear()、调用 `_update_radius_enabled()`、禁用 apply 等。

### BUG-015 注册表图标对所有盘写入，U 盘拔走后残留
- 位置：`main.py:2910-2918`、复选框默认勾选 `main.py:2274`
- 现象：`DriveIcons\<盘符>` 按盘符生效。U 盘在 F: 应用后拔走，键值仍指向 `F:\drive_icon.ico`；以后任何设备挂到 F: 可能继承旧配置；「恢复默认」只清当前盘。
- 证据：代码只判断复选框，不判断 `drive_type`。
- 修法：注册表仅对 `DRIVE_FIXED` 写；或记录本工具创建的盘符并在启动时清理失效项。

### BUG-016 图标与 autorun.inf 不是原子写入
- 位置：`main.py:2898`、`main.py:2904`
- 现象：直接 `open(...,"wb")` 覆盖；被 Explorer/杀软/同步盘占用时失败，可能留下新 ico + 旧 autorun 的半成品。
- 修法：写临时文件 + `os.replace()`；autorun 同理。

### BUG-017 「恢复默认图标」没有确认框
- 位置：`main.py:3175-3244`
- 现象：点一下立即删除 ico/autorun/注册表配置。误点无法撤销（回滚此时也失效，见 BUG-005）。
- 证据：无头调用 `_restore_icon`，`QMessageBox.question` 调用次数为 0。
- 修法：加 Yes/No 确认，说明将删除哪些内容。

### BUG-018 「恢复默认」不清理上一版图标备份
- 位置：`main.py:3192-3218`
- 现象：`drive_icon_prev.ico` 永远留在盘根目录（隐藏+系统）；多次应用还会累积 `autorun_backup_*.inf`。
- 证据：实测恢复后 `drive_icon_prev.ico` 仍存在。
- 修法：恢复时删除备份；第三方 autorun 备份可只保留最新一份。

### BUG-019 删除注册表项时遇到其他子键会整体报错
- 位置：`main.py:3248-3264`
- 现象：先删 `DefaultIcon`，再删整个 `DriveIcons\<盘符>`；若该键下还有其他子键（其他工具写入），`DeleteKey` 抛 OSError，`_restore_icon` 进入外层“恢复失败”。同时它会无差别删除第三方配置。
- 证据：monkeypatch `winreg` 模拟其他子键，`_delete_registry` 抛 `OSError(5, 'Access is denied')`。
- 修法：只删 `DefaultIcon`；盘符键为空再尝试删除；其他子键容错并提示。

### BUG-020 刷新图标缓存会执行两次 ie4uinit，WINDIR 缺省值写错
- 位置：`main.py:2659-2679`（WINDIR 在 2662，首次 ie4uinit 在 2667，`refresh_shell` 在 2676）
- 现象：`_refresh_icon_cache` 自己跑一次 `ie4uinit -show`，随后 `refresh_shell` 内部又跑一次；且 `ok=True` 只看进程能启动不看返回码。
- 证据：monkeypatch `subprocess.run` 计数 = 2。
- 修法：只调用一次；检查返回码；`C://Windows` 改为 `C:\\Windows`。

### BUG-021 批量应用逐盘刷新、包含系统盘、无进度反馈
- 位置：`main.py:2994-3044`，刷新在 `main.py:2922`，循环在 `3028-3031`
- 现象：每个盘各跑一次 `refresh_shell`（内含 `ie4uinit`，最长 8s），N 个盘串行阻塞；目标列表是“所有存在根目录的盘”，包含 C:；全程无进度条。
- 证据：2 个假盘批量应用，`refresh_shell` 调用次数 = 2；确认文案包含 `C:`。
- 修法：全部写完后统一刷新一次；排除系统盘或单独二次确认；加 QProgressDialog。

### BUG-022 无裁剪导出会继承隐藏+系统属性
- 位置：`main.py:3115-3123`
- 现象：无裁剪时 `shutil.copy2(drive_icon.ico, path)` 会连同 `HIDDEN|SYSTEM` 一起复制，导出的文件在桌面默认不可见。
- 证据：源 ico attrs=0x26，导出目标 attrs=0x26；有裁剪导出为 0x20（正常）。
- 修法：复制后 `clear_file_attributes(path)`，或 `shutil.copyfile` + 单独设置时间戳。

### BUG-023 只有 v2.2 遗留 `.drive_icon.ico` 时，状态/导出不认
- 位置：`main.py:446-449`（预览认）、`main.py:504`（状态不认）、`main.py:3115`（导出不认）
- 现象：`load_drive_icon` 会显示 legacy 图标，但 `custom_icon_status` 的 `icon_file` 只看新文件名，状态显示「默认图标」；「导出 .ico」提示“没有可导出的图标”。
- 证据：只有 legacy 文件的假盘，预览非空，状态为「默认图标」，导出警告 1 次、无文件。
- 修法：状态/导出同时检查 `LEGACY_ICON_FILENAME`。

### BUG-024 无裁剪导出不生成 PNG 套装（与 v2.11 文案不符）
- 位置：`main.py:3098-3110`（`_export_png_set` 只在 `has_image` 分支）
- 现象：导出盘上现有图标时只复制 ico，不生成 `<名称>_png/` 七尺寸套装。
- 证据：实测 ICO 存在、`_png` 目录不存在。
- 修法：无裁剪分支也从现有 ico 提取帧生成 PNG，或明确文档只对裁剪结果生成。

### BUG-025 0 字节 ICO 仍被当作可导出图标
- 位置：`main.py:3115-3123`
- 现象：盘上 `drive_icon.ico` 是 0 字节（下载中断/写失败）时，导出会复制一个 0 字节文件并提示成功。
- 证据：实测导出文件存在且大小为 0。
- 修法：导出前 `os.path.getsize > 0`，并用 PIL 验证可打开。

### BUG-026 autorun 识别有两处漏判
- 位置：`main.py:466-480`、`main.py:507`
- 现象：
  1. UTF-16 LE 无 BOM 的文件会被 `utf-16` + `errors="ignore"` 解成带 `\x00` 的字符串并提前返回，后续 gbk/utf-8 不再尝试，`"icon="` 匹配失败。
  2. `Icon = third.ico`（等号两边有空格）不匹配 `"icon="`。
- 证据：UTF-8 BOM / UTF-8 无 BOM / UTF-16 BOM / GBK 都能识别；UTF-16LE 无 BOM 和 `Icon =` 都返回 `autorun_icon=False`。
- 修法：按 BOM 选编码；无 BOM 时优先去 NUL 后匹配；正则 `icon\s*=`。

### BUG-027 主题切换后左栏状态颜色不刷新
- 位置：`main.py:2403-2413`（写死当次主题色）、`main.py:2716-2741`（切主题不重写 HTML）
- 现象：深色下选中盘显示 `#3fb950`，切浅色后仍是 `#3fb950`；只有重新选盘才会变。
- 证据：只切主题，`lbl_drive_info.text()` 完全不变；重新 `_on_drive_selected` 后才变。
- 修法：切主题后重新生成当前详情，或改用 QSS/调色板而非内联 HTML 颜色。

### BUG-028 锁定 1:1 的提示文案与实际行为相反
- 位置：`main.py:2830-2833`
- 现象：状态栏说“输出时会拉伸为正方形”，v2.8 起已改为保持长方形、不拉伸。
- 修法：改成“输出按裁剪框宽高比生成，不拉伸”。

### BUG-044 同一盘符热插拔换设备会串盘，可能把旧图标写到新盘
- 位置：`main.py:1952`（`_crop_states` 按盘符存）、`main.py:2375`（`same` 只比盘符）、`main.py:2332`（刷新按盘符保持选择）、`main.py:431`（`scan_drives` 丢弃卷序列号 `_serial`）、`main.py:2950/3052/3179`（应用/回滚/恢复直接用 `entry.root`）
- 现象：`_crop_states` 的键是盘符（`"Q"`），不是卷身份；`_current` 的“同一磁盘”判断也只比盘符。U 盘 A 在 Q: 编辑裁剪 → 拔掉 A、插入 U 盘 B（仍为 Q:）→ 刷新或直接选中后，B 的详情更新为 B，但画布仍是 A 的裁剪图；此时点“应用/恢复/改名/回滚”操作的是 B 的 `Q:\`，会写入 A 的图标或删除 B 的配置。
- 证据：
  - 不刷新直接切到同盘符的 B：`current=U盘B`，`cropper.has_image=True`，画布中心像素仍是 A 的 `(255,0,0,255)`。
  - 刷新到同盘符的 B：`current=U盘B`，`cropper.has_image=True`，进入了裁剪态（继承了 A 的暂存）。
  - `get_volume_info` 已经返回卷序列号，但 `scan_drives` 用 `_serial` 丢弃，`DriveEntry` 没有保存。
- 修法：把卷序列号（或 `root + serial`）纳入 `DriveEntry`；`_crop_states` 和 `_current` 用卷身份做键；刷新发现同盘符但卷身份变化时清空对应裁剪态并强制回到预览；应用/恢复/改名/回滚前校验卷身份，不匹配就提示“磁盘已更换，请重新选择”。

### BUG-046 宣称的 PyQt6 回退分支实际不可用（`qimage_to_pil` 崩溃）
- 位置：`main.py:535-550`，核心在 541-542：
  ```python
  ptr = converted.constBits()
  data = bytes(ptr)
  ```
- 现象：PySide6 的 `constBits()` 返回 memoryview，`bytes()` 可用；PyQt6 返回 `sip.voidptr`，未 `setsize()` 时 `bytes(ptr)` 抛 `IndexError: PyQt6.sip.voidptr object has an unknown size`。回退分支因此无法加载任何图片：预览静默失败，应用/导出报“图片无法读取/应用失败”。
- 证据：屏蔽 PySide6 强制走 PyQt6，`QApplication`/`QImage` 正常，`M.qimage_to_pil(img)` 在 `main.py:542` 抛 `IndexError`。把实现改成 `ptr = converted.constBits(); ptr.setsize(converted.sizeInBytes()); data = bytes(ptr)` 后，PyQt6 下主窗口/预览/导出/应用全部正常。
- 修法：按上面方式 `setsize`；或用 `converted.bits()` + `sizeInBytes`；同时把 `QT_API == "PyQt6"` 纳入测试矩阵。

### BUG-047 手机 JPEG 的 EXIF 方向被忽略，照片会横着进来
- 位置：`main.py:2555`（`QImage(path)`）
- 现象：`QImageReader.autoTransform()` 默认是 `False`，`QImage(path)` 不会应用 EXIF Orientation。手机竖直拍摄的照片（Orientation=6）会以 200×100 的原始横图加载，而不是 100×200 的显示方向；用户只能自己先旋转图片。
- 证据：用 Pillow 写一个 200×100、Orientation=6 的 JPEG；`QImageReader.autoTransform() == False`，`QImage(path).size() == (200, 100)`；期望 100×200。
- 修法：
  ```python
  reader = QImageReader(path)
  reader.setAutoTransform(True)
  img = reader.read()
  ```
  或先用 Pillow `ImageOps.exif_transpose`。
- 严重度：P1（手机照片是最常见的图标来源之一）。

### BUG-048 恢复默认图标不会还原第三方 `autorun.inf`
- 位置：`main.py:2886-2896`（应用时备份第三方 autorun）、`main.py:3192-3203`（恢复时只删自家 autorun）
- 现象：盘上原有第三方 `autorun.inf` 时，应用图标会把它备份成 `autorun_backup_*.inf` 再覆盖；「恢复默认图标」只删除带本工具标记的 `autorun.inf`，**不会把备份还原成 `autorun.inf`**。第三方盘符图标/菜单配置被永久留在备份文件里，盘上不再生效。
- 证据：真实 E: exFAT 临时目录测试：
  1. 写入第三方 `[Autorun] Icon=WEPE.ICO,0`
  2. 应用图标 → 生成 `autorun_backup_20261204_213926.inf`，内容为第三方原文
  3. 恢复默认 → `drive_icon.ico`/`autorun.inf` 被删除，`WEPE.ICO` 保留，但 `autorun.inf` 没有从备份还原
- 修法：恢复时若存在本工具生成的 `autorun_backup_*.inf`，取最新一份复制回 `autorun.inf`（保留原属性），再清理备份；或在恢复前询问“是否还原原来的 autorun.inf”。
- 严重度：P1（PE/工具盘的原配置会静默失效）。

### BUG-049 真实环境确认了 BUG-016/017/018/005/020/022/024 不是理论问题
- 真实 SanDisk PE U 盘（E: exFAT 56.6GB，F: FAT PE 297.8MB）测试结果：
  - E:/F: 都有本工具生成的 `autorun.inf`（UTF-16 BOM、标记、Icon）和 `drive_icon.ico`；状态正确识别为「自定义 · autorun」，预览 256。
  - E: 根目录真实存在 `drive_icon_prev.ico`（110661 字节，0x26），确认 BUG-018 的备份残留。
  - 文件被独占占用时写入直接 `PermissionError`，确认 BUG-016 非原子写。
  - 恢复默认 `QMessageBox.question` 调用 0 次，确认 BUG-017。
  - 恢复后回滚只生成 ico、没有 autorun，状态「图标未生效」，确认 BUG-005。
  - `_refresh_icon_cache` 实测 117ms、ie4uinit 调用 2 次，确认 BUG-020。
  - 从 E: 导出的现有 ico 实测 attrs=0x26（隐藏+系统），确认 BUG-022。
  - 无裁剪导出没有 `_png` 套装，确认 BUG-024。
  - 真实 exFAT 写入 77ms；ICO 7 层；ico/autorun attrs=0x26；UTF-16 BOM 正确；只读文件可清属性后覆盖；遗留 `.drive_icon.ico` 被清理。
  - 真实注册表用非法盘符 `~` 写入/读取/删除 `DriveIcons\~\DefaultIcon` 成功，随后清理。
  - 真实 E: 裁剪导出 attrs=0x20（正常）、PNG 套装 7 个。

### BUG-050 真实字体下磁盘列表只显示第一行，类型/容量/已自定义全部丢失
- 位置：`main.py:2349-2352`（item text 用 `\n` 拼两行、`setSizeHint(QSize(0, 52))`）；使用默认 `QStyledItemDelegate`
- 现象：Windows 平台真实字体下，列表项只显示第一行并以 `...` 省略；E/F/C/D 全部是 `E: ST2ANGE ★...`、`C: OS...`，第二行“可移动磁盘 · 56.6 GB · 已自定义”完全不渲染。用户看不到类型、容量和是否已自定义。
- 证据：Windows 平台 + Microsoft YaHei 真实字体截图 `review_screenshots/ui_1180x760_real_font_before_fix.png` 与 `review_screenshots/ui_980x640_real_font_before_fix.png` 均只显示单行；`QListWidget` 默认 delegate 对含 `\n` 的文本按单行省略。offscreen 无中文字体时文本宽度不同，会误显示为两行（之前的截图因此漏报）。修复后见 `ui_1200x760_real_font_fixed.png`。
- 修法：自定义 `QStyledItemDelegate`，用 `QTextLayout` / 两个 `drawText` 矩形显式画两行；或改用自定义 item widget；同时按真实字体行高调整 `sizeHint`（52px 对两行 13px 字体偏紧）。
- 补充根因：`QStyleOptionViewItem` 会把 `\n` 规范化为 `U+2028`；第一版 delegate 只按 `\n` 分割，导致选中行整段被 elide 到“自”。修复时统一 `replace("\u2028","\n")` 后再分行。
- 严重度：P1（信息丢失，不影响写盘）

### BUG-051 分区标题/标签继承全局背景，白色卡片上出现灰色矩形
- 位置：`build_stylesheet` 的 `QWidget { background: bg; }`
- 现象：`QLabel` 没有透明背景，所有 SectionTitle/Subtitle 在白色卡片上显示成一条浅灰矩形（“目标磁盘”“裁剪区域”“效果预览”“当前形状”“磁盘名称”等）。
- 修复：补 `QLabel { background: transparent; }`（`QLabel#HintBar`/`AuthorBadge` 的专用背景仍然生效）。
- 证据：用户提供的 2.12.0 截图；修复后见 `review_screenshots/ui_light_1200x760_real_font_fixed.png`。

### BUG-052 QLineEdit 未样式化，输入框与卡片背景混在一起
- 位置：`build_stylesheet`
- 修复：补 `QLineEdit` 背景 `panel_alt`、边框、圆角、内边距和 focus 边框；浅色/深色主题都一致。

### BUG-053 未勾选描边/阴影时相关控件仍显示并占位，右栏被挤到只剩两行阴影参数
- 位置：`_update_radius_enabled` 只 `setEnabled` 不 `setVisible`
- 现象：描边/阴影未勾选时，颜色、滑块、四个阴影行仍占高度；1200×800 下右栏只露出“方位/距离”，透明/模糊被滚出视口，看起来像少了控件。
- 修复：勾选状态为假时 `setVisible(False)` 隐藏描边/阴影控件；勾选后再显示。右栏未勾选时干净且无需滚动。
- 证据：修复后截图 `review_screenshots/ui_light_1200x760_real_font_fixed.png`，右栏只剩两个复选框和操作按钮。

### BUG-054 启用态「确定并应用图标」按钮不可见但仍可点击
- 位置：`_build_ui` 的 `action_box.setStyleSheet("background: transparent;")`
- 现象：按钮 enabled=True、visible=True、几何位置正常、点击能触发保存，但截图上是一片空白。
- 根因：给 `action_box` 设置的全局 `"background: transparent;"` 内联样式会作用到所有子控件，覆盖 `QPushButton#Primary` 的蓝色背景；Primary 的白色文字落在白色卡片上 → 看不见。
- 修复：`action_box`/`right_inner`/`right_scroll` 改为 objectName + 精确 QSS 选择器（`QWidget#ActionBox` 等），不再向下覆盖按钮样式。
- 证据：修复前红圈截图；修复后 `review_screenshots/ui_checked_controls_fixed.png` 中按钮为蓝色可见。

### BUG-055 勾选「描边/阴影」后 checkbox 指示器消失
- 位置：`_on_stroke_toggled` / `_on_shadow_toggled` 与 `QCheckBox` 原生 indicator
- 现象：勾选后控件行出现了，但左侧的勾选框变成空白，无法判断是否已启用。
- 根因：QSS 状态缓存在程序化 `setChecked` 后未重绘原生 indicator；`unpolish/polish` 还受父容器 backing store 影响。
- 修复：显式绘制 `QCheckBox::indicator`（accent 底 + 白色 `check.png` 对勾）；切换后 `unpolish/polish + repaint`。
- 证据：`review_screenshots/ui_checked_controls_fixed.png`，描边/阴影/注册表均显示蓝色对勾。

---

## 三、P2 · 性能 / 代码质量 / 文档

### BUG-029 大图拖动时预览每次 77~81ms
- 位置：`main.py:535-550`（全图 QImage→PIL）、`main.py:919-965`、`main.py:2579-2598`
- 证据：4000×3000 图，`cropped_pil(512)` 平均 77.2ms/次，`_update_previews` 平均 80.7ms/次；拖动时 `cropChanged` 每移动一次就触发一次。
- 修法：`set_image()` 时缓存 PIL 图；预览用 QTimer 合并到 30~50ms；预览可直接在 176px 合成。

### BUG-030 一次滑块变化会重复计算 3 次预览
- 位置：`main.py:2602-2614`
- 现象：`cropper.set_shape` 已 emit `cropChanged` → `_update_previews`，外面又手动调用；实测 `_on_radius_changed(30)` 触发 `compose_frame` 3 次。
- 修法：去掉手动重复调用，只依赖信号或只手动调用一次。

### BUG-031 刷新 + 选盘会重复读取 autorun/注册表 28 次（2 个盘）
- 位置：`main.py:2348`、`2383-2386`、`2517`
- 现象：`drive_has_custom_icon` / `describe_icon_status` / `custom_icon_status` 各自重新读文件+注册表；`_refresh_drives` 还会通过选中回调再读一遍。
- 证据：2 个假盘刷新+选中一次，读取计数 28。
- 修法：每次刷新/选中只调用一次 `custom_icon_status`，把结果传下去。

### BUG-032 主题不持久化、不跟随系统实时变化
- 位置：`main.py:1935`、`1995-2000`、`2712-2721`
- 现象：每次启动回到「跟随系统」；手动选深色重启丢失；系统切换深浅色不刷新。
- 修法：QSettings 保存；Qt 6.5+ 接 `colorSchemeChanged`。

### BUG-033 无全局异常钩子 / 日志
- 位置：`main.py:3321-3331`、`main.py:2597-2598`
- 现象：windowed exe 未捕获异常直接退出无提示；`_update_previews` 的 `except: pass` 会静默吞错，预览不更新也查不到原因。
- 修法：`sys.excepthook` + `logging` 到 `%LOCALAPPDATA%`；吞异常处至少记日志。

### BUG-034 右栏操作按钮在 720/760 高度下需要滚动
- 位置：`main.py:2203-2311`
- 现象：1180×760 scroll max=30，批量/回滚被截；1280×720 scroll max=70，刷新缓存/批量/回滚不可见；1440×900 全部可见。主按钮「确定并应用」在 760/720 仍可见。
- 修法：主操作固定在卡片底部，只让参数区滚动。

### BUG-035 README 的运行/打包/目录说明全部对不上
- 位置：`README.md`
- 现象：
  - 说 `main.py` 在根目录，实际在 `src/`；“运行 `python main.py`”“打包 `pyinstaller ... main.py`”按 README 执行会直接找不到文件。
  - 说 `smoke_test.py` 在根目录，实际在 `src/`。
  - 说“约 1500 行”，实际 3335 行。
  - 说 36 项断言；`使用说明.txt` 说 143 项；实测 `smoke_test.py` 有 152 个 `check()` 调用点、运行时 169 项。
  - 打包命令缺少 `--icon src/app.ico`、`--uac-admin`、`--version-file src/version_info.txt`；现有 exe 实测含 `requireAdministrator`、VersionInfo 2.11.0、`app.ico`/`qtbase_zh_CN.qm`，说明实际不是按 README 命令构建的。
- 修法：README 全部改成 `src/...`，补全打包参数，更新测试数量。

### BUG-045 `使用说明.txt` 与实际行为不一致
- 位置：`使用说明.txt:50-53`
- 现象：
  - 说“预览态下「应用」「导出」「形状」是灰的”，但 v2.11 起导出按钮在预览态是可点的（`smoke_test.py:295` 也断言可点）。
  - 说阴影“图标会自动整体内缩一圈”“阴影不会被画布边缘切掉”，实际只内缩 1px、方形图标阴影完全不可见（BUG-004）。
  - 说 `src\smoke_test.py（143 项测试）`，实际 169 项。
  - 说“本地磁盘额外写注册表”，实际复选框默认勾选时 U 盘也会写注册表（BUG-015）。
- 修法：与代码一起更新；阴影条目在修复 BUG-004 后重写。

### BUG-036 文件头版本号不一致
- 位置：`main.py:7` 写“版本 : 2.1.0”，`main.py:109` 是 `2.11.0`。
- 修法：改成 2.11.0 或删掉重复。

### BUG-037 死代码 / 未使用符号
- `make_square_icon()`（561）无调用；`_source_path`（1951/2559）只写不读；`APP_REPO` 未使用；`btn_export_tip`（2288）未使用。
- 未使用导入：`QBuffer`、`QByteArray`、`QIODevice`、`QPoint`、`QTimer`、`QGroupBox`、`QSpacerItem`、`QSplitter`（PyQt6 分支同样）。
- `smoke_test.py:288` 有无意义表达式。

### BUG-038 原冒烟测试的覆盖盲区与副作用
- `smoke_test.py:211/724` 直接调 `_export_ico()`，所以 BUG-001 测不出。
- 没有测 `_restore_icon`、窗口 resize、滚轮缩放、透明源图、阴影可见性、键盘按钮同步、无盘状态。
- `[14]` 对假盘 X/Y 调 `_apply_icon`，默认勾选注册表，管理员运行时真的会写 `HKLM\...\DriveIcons\X/Y`；应打桩 `_write_registry`。
- `[36]` 只验证“图标本体尺寸一致”，无法发现阴影完全不可见。
- 建议：关键交互全部走 `.click()`；补上述场景；测试结束清理临时目录。

### BUG-039 无裁剪导出仍可能继承只读属性
- 与 BUG-022 同源：`copy2` 会复制源文件的只读标记/时间戳；目标可能变成只读，后续覆盖困难。
- 修法：复制后统一 `clear_file_attributes`。

### BUG-040 `registry_icon_path` 不校验目标是否存在
- 位置：`main.py:483-495`、`main.py:507`
- 现象：注册表值存在但指向的文件已删除时，状态仍显示“自定义 · 注册表”，U 盘列表显示“已自定义”，实际资源管理器可能显示默认/空白图标。
- 修法：读取值后解析路径并检查文件存在；缺失时标记为“注册表（文件缺失）”。

### BUG-041 4K/大窗口下棋盘格绘制成本高（潜在）
- 位置：`main.py:1158-1172`、`main.py:1914-1927`
- 现象：每帧按 12px 网格逐格 `fillRect`；600×600 约 2500 次（实测 grab 2.1ms，尚可），4K 全屏约 5.7 万次，连续拖动会明显掉帧。
- 修法：用 QPixmap 平铺 QBrush 一次绘制；缓存颜色。

### BUG-042 `_show_drive_preview` 里导出按钮先禁用又启用（死代码）
- 位置：`main.py:2525-2527`
- 修法：删掉两行或只留一次。

### BUG-043 `apply_stroke` 的颜色带会压到原图边缘（透明度叠加）
- 位置：`main.py:707-741`
- 说明：描边会先把原图缩小 `pad` 再叠加色带；半透明描边和抗锯齿边缘叠加后，内边缘会混色。现有测试只验证 alpha 128 的环，未验证原图边缘。属视觉细节，优先级低。

---

## 四、已动态验证“不是 bug”的项（避免误修）

1. `clear_file_attributes` 对只读/隐藏/系统文件有效（实测 0x21/0x26 → 0x20，写权限恢复）。
2. GBK / UTF-8（带/不带 BOM）/ UTF-16（带 BOM）的第三方 autorun 都能识别；只有 UTF-16LE 无 BOM 与 `Icon =` 空格格式漏判（见 BUG-026）。
3. 裁剪导出生成的 ICO 属性正常（0x20），不会隐藏。
4. 极端宽高比 2000×50 仍能生成 7 层 ICO，无异常。
5. `qtbase_zh_CN.qm` 在 venv 和现有 exe 中都存在，翻译可用。
6. 深色/浅色 QColorDialog、QMessageBox 截图外观正常，无明显样式崩坏。
7. `_apply_icon` 处理 1200×900 图 + 描边 + 阴影总耗时约 168ms（不含 ie4uinit/注册表），可接受；真正的卡顿是拖动预览的 77~81ms/次。
8. 原 `smoke_test.py` 打桩后 169 项全过，说明现有功能主路径没有回归。
9. 拖拽到 MainWindow、裁剪画布、磁盘列表都能导入图片；裁剪坐标（含 2x 缩放、1000×200 非正方形）实测与图像区域一致；损坏图片、扫描异常、目标盘拔出都有提示且不崩溃。
10. 真实 Windows 11 Shell 图标验证：E/F 的 `SHGetFileInfoW(SHGFI_ICONLOCATION)` 指向各自 `drive_icon.ico`，Windows 平台 Qt 图标与文件差异 0.17/0.04；autorun 图标机制在这台机器上实际有效。offscreen 下的 `QFileIconProvider` 通用图标是 Qt 回退，不是软件问题。
11. 真实 `DriveIcons` 注册表机制验证：D: 写入后 Shell icon location 变为 `E:\drive_icon.ico`（iIcon 50），删除后恢复 `imageres.dll`；6 项检查全过，临时键无残留。

### 真实 U 盘测试记录（2026-12-04）
- 硬件：SanDisk 3.2Gen1 57.3GB，MBR，两个分区：
  - E: exFAT 56.6GB，卷标 `ST2ANGE`（数据分区）
  - F: FAT 297.8MB，卷标 `PE`（PE 启动分区，全程只读）
- 现有真实状态：E:/F: 都已存在本工具生成的 `autorun.inf`（UTF-16 BOM、标记、`Icon=drive_icon.ico,0`）和 `drive_icon.ico`；E: 根目录还有 `drive_icon_prev.ico`（110661 字节，0x26），确认备份残留 BUG-018。
- 真实测试共 **54 项，54 通过 0 失败**，写入严格限制在 `E:\_DriveIconStudio_test_<pid>\`：
  - 扫描/状态/预览：E/F 识别为可移动、状态「自定义 · autorun」、预览 256；UI 列表显示 ★ 和「已自定义」。
  - 真实 exFAT 写入：77ms；ico/autorun attrs=0x26；UTF-16 BOM；ICO 7 层；只读文件可清属性后覆盖；遗留 `.drive_icon.ico` 被清理。
  - 备份/回滚：第二次应用生成 `drive_icon_prev.ico`，回滚字节一致。
  - 文件占用：独占锁定时再次应用直接 `PermissionError`（确认 BUG-016 非原子写）。
  - 第三方 autorun：应用时备份成功；恢复默认后第三方 `autorun.inf` 没有还原（BUG-048）；`WEPE.ICO` 未误删。
  - 恢复默认：无确认框（BUG-017）；残留 `drive_icon_prev.ico`（BUG-018）；恢复后回滚只恢复 ico、无 autorun（BUG-005）。
  - 真实注册表：`DriveIcons\~\DefaultIcon` 写入/读取/删除成功，使用非法盘符 `~`，不碰真实盘符，随后清理。
  - 真实缓存刷新：`_refresh_icon_cache` 117ms，ie4uinit 调用 2 次（BUG-020）。
  - 真实导出：E: 现有 ico 导出 attrs=0x26、无 PNG 套装（BUG-022/024）；裁剪导出 attrs=0x20、PNG 套装 7 个。
- 额外 NTFS 测试（D: 数据盘临时目录 `D:\_DriveIconStudio_test_<pid>\`）：**13 项 / 13 通过**，写入 52ms；ico/autorun attrs=0x26；UTF-16 BOM；ICO 7 层；备份/回滚；文件锁失败；第三方 autorun 不还原（BUG-048）；清理成功。
- 额外只读/卷标测试：**18 项 / 18 通过**
  - C/D 选中、预览 256、预览态应用按钮禁用；D 无自定义图标时导出给出警告且不生成文件。
  - 改名校验：`A/B`、exFAT 12 字符、33 字符均被拦截，`SetVolumeLabelW` 调用 0 次；名称未变化时不调用。
  - E: 卷标真实往返：`ST2ANGE` → `测试盘` → `ST2ANGE` 成功，文件系统/序列号不变，`autorun.inf` SHA-256 未变化。
- 打包 exe：默认 Windows 平台启动后存活 10 秒，无崩溃，随后结束；onefile 的 bootloader 子进程需按进程树清理（本次已清理）。`QT_QPA_PLATFORM=offscreen` 不适用于该 onefile 包（offscreen 插件未打包），只影响无头测试，不影响正常 GUI 使用。
- 真实 Shell 图标验证（Windows 11 26100）：
  - 原生 `SHGetFileInfoW(SHGFI_ICONLOCATION)`：E → `E:\drive_icon.ico`，F → `F:\drive_icon.ico`，系统索引 50/51；C/D → `imageres.dll` 通用图标。
  - Windows 平台（非 offscreen）的 `QFileIconProvider` 取到的 Shell 图标与 `drive_icon.ico` 平均差异：E 0.17、F 0.04（基本一致），证明 autorun 图标实际生效。
  - 临时写入 `DriveIcons\E\DefaultIcon` 再删除，确认没有残留；因为 autorun 已生效，写入前后图标位置/索引不变。
  - 本地固定盘 D: 注册表机制：写入 `DriveIcons\D\DefaultIcon = E:\drive_icon.ico,0` 后，Shell icon location 从 `imageres.dll` 变为 `E:\drive_icon.ico`（iIcon 50）；删除后恢复 `imageres.dll`。6 项检查全过，临时键已清理，D: 根目录未改动。
  - 备注：offscreen 下 `QFileIconProvider` 返回通用软盘图标是 Qt 回退，不是软件 bug，不能用来判断 Shell 实际图标。
- 清理核验：E:/F:/D: 临时目录均已删除；E:/F: 根目录原 `autorun.inf`/`drive_icon.ico`/`drive_icon_prev.ico` 的大小、属性、mtime 与测试前完全一致；E: 最终卷标 `ST2ANGE`；`DriveIcons` 下无残留 `E`/`D`/`~` 键。

### 截图证据
- `review_screenshots/ui_1180x760_real_font_before_fix.png` / `ui_980x640_real_font_before_fix.png`：修复前，列表单行、滑块被裁、布局挤压。
- `review_screenshots/ui_1200x760_real_font_fixed.png` / `ui_1200x720_real_font_fixed.png`：修复后，列表两行、滑块完整、右栏操作固定可见。
- `review_screenshots/ui_light_1200x760_real_font_fixed.png`：修复后浅色主题。
- `review_screenshots/shell_E.png` 与 `review_screenshots/drive_icon_E.png`：Windows Shell 实际图标 vs 盘上 `drive_icon.ico`，肉眼基本一致，证明 autorun 图标生效。

---

## 五、测量数据汇总（无头 Qt / Pillow）

| 项目 | 结果 |
|---|---|
| 导出按钮点击 | 无文件、无对话框调用（BUG-001） |
| 恢复默认后 has_image | True（BUG-002） |
| 透明源图圆内 alpha | 0 → 255（BUG-003） |
| 方形+阴影差异像素 | 1020（仅 1px 边框，BUG-004） |
| resize 前后图像坐标 | (249,99,702,702) → (212,212,526,526)，漂移 175.5px（BUG-006） |
| 非居中滚轮缩放漂移 | 35.4px（BUG-012） |
| 按 1 后按钮 checked | square=False, circle=True（BUG-011） |
| 焦点在输入框按 1 | shape 不变，输入框变 `'1'`（BUG-013） |
| 单次滑块变化 compose 次数 | 3（BUG-030） |
| 无盘刷新残留 | usage=600、preview 非空、apply/shape 仍启用（BUG-014） |
| 2 个盘刷新+选中读取 autorun/注册表 | 28 次（BUG-031） |
| 2 个盘批量应用 refresh_shell | 2 次（BUG-021） |
| 刷新图标缓存 ie4uinit | 2 次（BUG-020） |
| 大图 cropped_pil / _update_previews | 77.2ms / 80.7ms（BUG-029） |
| 画布 grab（600²，含棋盘格） | 2.1ms |
| 无裁剪导出 attrs | 0x26（BUG-022） |
| 裁剪导出 attrs | 0x20（正常） |
| 1180×760 滑块右/卡片右 | 877 / 844，溢出 33px（BUG-009） |
| 980×640 滑块右/卡片右 | 750 / 644，溢出 106px（BUG-009） |
| 980×640 cropper / 卡片 | 420×420 / 304 宽，横向裁切；提示栏重叠 106px（BUG-010） |
| 1234×704 提示栏重叠 | 16px（BUG-010） |
| 右栏 scroll max（760/720/640） | 30 / 70 / 150（BUG-034） |
| 修复前 exe | 54,477,140 B，VersionInfo 2.11.0 |
| 修复后 exe | 55,053,664 B，VersionInfo 2.13.0，含 requireAdministrator/app.ico/check.png/qtbase_zh_CN.qm；启动存活测试通过 |
| 同盘符换设备 | current=U盘B，cropper 仍是 U盘A 的红色裁剪图；刷新后仍进入 A 的裁剪态（BUG-044） |
| PyQt6 回退 | `qimage_to_pil` 抛 IndexError；修正 `setsize` 后主窗口/预览/导出/应用正常（BUG-046） |
| EXIF Orientation=6 JPEG | QImageReader.autoTransform=False，QImage 200×100 未旋转（BUG-047） |
| 真实 U 盘测试 | E: exFAT 56.6GB + F: FAT PE 297.8MB，54 项 / 54 通过 |
| 真实 exFAT 写入 / 刷新 | `_write_icon_to` 77ms；`_refresh_icon_cache` 117ms、ie4uinit 2 次 |
| 真实 NTFS 写入 | D: 临时目录 13 项 / 13 通过，写入 52ms |
| 真实 UI / 卷标 | C/D 只读 UI + 改名校验 + E: 卷标往返 18 项 / 18 通过 |
| 真实 Shell 图标 | E/F icon location=`drive_icon.ico`，Windows 平台 Qt 图标差异 0.17/0.04 |
| 真实 DriveIcons 注册表 | D: 写入后 icon location=`E:\drive_icon.ico`（iIcon 50），删除后恢复 imageres.dll；6 项 / 6 通过 |
| 真实字体布局 | 1180 滑块右 872 / 卡片右 844（28px）；980 apply bottom 529 / viewport 523（裁 6px）；列表第二行不渲染（BUG-050） |
| 真实 E: 根目录备份 | `drive_icon_prev.ico` 110661 字节、attrs=0x26（BUG-018） |
| smoke_test | 152 个 check() 调用点，运行 169 项，全过 |

---

## 六、修复优先级建议

1. **第一批（功能性 / 安全）**：001、002、003、004、005、007、008、009、010、044、046、047、048
2. **第二批（交互与数据一致性）**：006、011、012、013、014、015、016、017、018、019、022、023、024、025、026、027、028、045、050
3. **第三批（性能/文档/质量）**：020、021、029~043
4. 每批修复后补对应无头测试；重点把按钮 `.click()` 路径、恢复/回滚、窗口缩放、透明源图、阴影可见性纳入 `smoke_test.py`。

---

## 七、修复状态（v2.12.0 → v2.13.0，2026-12-04/05）

- 修复范围：001~036、039~042、044~048、050~055；049 为真实环境复核记录。另按需求移除了圆角预设、刷新图标缓存、批量应用、回滚图标，并新增多选应用与图片文件夹导出。
- 验证结果：
  - 原 `smoke_test.py`：**167 / 167 通过**
  - 新增 `src/regression_test.py`：**67 / 67 通过**
  - 真实 U 盘后修复测试：E: exFAT 临时目录 **19 / 19 通过**；E:/F: 根目录文件大小、属性、mtime 未变
  - PyQt6 回退：MainWindow / 预览 / 导出 / 应用全部正常
  - 发布产物：`DriveIconStudio.exe` 已重建为 v2.13.0（55,053,664 B，含 requireAdministrator/app.ico/check.png/qtbase_zh_CN.qm），启动存活测试通过
  - 真实字体截图：`review_screenshots/ui_1200x760_real_font_fixed.png`、`ui_1200x720_real_font_fixed.png`、`ui_light_1200x760_real_font_fixed.png`
- 关键行为变化：
  - 恢复默认会先确认，删除旧备份，并还原第三方 `autorun.inf`；回滚功能已移除，应用不再生成 `drive_icon_prev.ico`。
  - 写入改为同目录临时文件 + `os.replace`；文件被占用时原文件保持不变。
  - 注册表只写本地固定盘；U 盘只写 autorun。
  - 裁剪态按卷序列号记忆；应用/改名/恢复前校验卷身份。
  - 最小窗口 1200×720，默认 1280×800；右栏操作按钮固定在滚动区外。
  - 列表改为自绘两行；第二行显示类型/容量/自定义状态。
  - 导出改为一个文件夹：`icon.ico` + 7 张 PNG。
  - 左侧 Ctrl / Shift 多选磁盘后，一次应用写入所有选中磁盘；每块盘使用自己的图片/裁剪，形状/描边/阴影/颜色同步。
- 仍未处理（低优先级）：037 仍有少量未使用导入、043 描边内边缘混色；038 已打桩注册表/刷新并由 regression_test 覆盖按钮点击，原 smoke_test 其余断言未改写。

## 八、v2.13.0 功能新增与验证（2026-12-05）

- **每盘独立图片/裁剪**：`_crop_states` 保存每块盘的图片、裁剪框、缩放；多选应用时逐盘渲染后写入，不再把当前盘的一张图套给所有盘。
- **行级拖放**：`DriveListWidget` 接收图片拖放，命中左侧某一行后只把图片挂到该盘并选中，不自动写盘；确认裁剪后再点应用。
- **自定义描边取色器**：HSV 色块十字、色相条、A 通道横向长条、桌面全屏吸管；拖动/吸色时主预览实时更新，取消恢复原色。
- **裁剪方向键**：↑↓←→ 移动裁剪框 1px，Shift+方向键 10px，到边界自动停住。
- **样式同步**：多选时形状/弧度/描边/阴影/颜色使用当前全局样式；图片和裁剪互不影响。
- **验证**：`smoke_test.py` 167 / 167；`regression_test.py` 67 / 67；PyQt6 回退含颜色选择器正常；最终 exe 启动存活、`check.png` 已打包。
- **截图**：`review_screenshots/color_picker_v213.png`（实时取色器）、`review_screenshots/ui_checked_controls_fixed.png`（主界面描边/阴影勾选态）。

---

## 附：复现方式

- 无头 Qt：`PYTHONPATH=D:\DriveIconStudio\src`，`QT_QPA_PLATFORM=offscreen`，构造 `M.MainWindow()`，用 `QTest`/`QApplication.sendEvent` 发鼠标/键盘事件，`widget.grab().save(...)` 截图。
- 纯 Pillow：直接调用 `apply_shape_mask` / `compose_frame` / `apply_shadow`，对 256 方形做逐像素 diff。
- 建议后续把本次的动态探针固化为 `tests/test_ui_offscreen.py`，并在 CI 中打桩 `_write_registry`、`refresh_shell`。
