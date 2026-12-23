# Windows 鼠标指针自定义器 (MouseCursorCustomizer)

一个基于 WPF (.NET 8) 的 Windows 鼠标指针自定义工具，附带 **100 套内置指针模板**。

## 功能

- **浏览光标**：选择任意目录（默认 `C:\Windows\Cursors`），列出所有 `.cur` / `.ani` 文件，实时预览各尺寸图像与热点；可把选中的单个 `.cur` 应用为系统箭头指针。
- **指针模板（100 套）**：内置 100 套完整指针方案，每套包含 17 个光标角色（Arrow / Help / AppStarting / Wait / Crosshair / IBeam / NWPen / Hand / No / Pin / Person / UpArrow / SizeNS / SizeWE / SizeNWSE / SizeNESW / SizeAll），可整套预览并一键应用到系统。
- 每个 `.cur` 内含 **全尺寸阶梯（32, 48, 64, 80, 96, 112, 128, 144, 160, 176, 192, 208, 224, 240, 256 px，覆盖 Windows “指针大小”1–15 级全部原生尺寸）**，并采用 4× 超采样抗锯齿渲染，任何指针大小都直接取原生图、不放大，保持清晰。
- 模板帧使用 **PNG 压缩**存储，100 套仅约 24 MB（未压缩 BMP 会达 2.6 GB）。
- 应用方式为写入 Windows 光标方案（`HKCU\Control Panel\Cursors`）并 `SPI_SETCURSORS` 重新加载——这样在“设置 → 鼠标指针大小”里调大指针时，系统会按新尺寸重新取原生分辨率，而不是把单张位图放大变糊。
- **恢复系统默认指针**：首次应用前会自动备份你原来的方案，随时一键还原。

## 运行

```powershell
dotnet run --project C:\code\mySelf\windowcursor\MouseCursorCustomizer
```

或直接双击：

```
C:\code\mySelf\windowcursor\MouseCursorCustomizer\bin\Debug\net8.0-windows\MouseCursorCustomizer.exe
```

## 目录结构

- `MouseCursorCustomizer/` — WPF 应用源码
  - `CurParser.cs` — `.cur` 解析器（32bpp / 8bpp / 1bpp / PNG 帧，含透明处理）
  - `templates/` — 100 套内置模板（每套 17 个 `.cur`，运行时自动定位，不复制进 bin）
- `tools/`
  - `cur_pack.py` — `.cur` 打包/解包（DIB 或 PNG 帧）
  - `cursor_draw.py` — 指针形状绘制库（4× 超采样抗锯齿）
  - `gen_templates.py` — 生成 100 套模板

## 重新生成模板

```powershell
cd C:\code\mySelf\windowcursor\tools
python gen_templates.py
```

## 说明

- 通过注册表方案安装，17 个角色（含 `NWPen`）都会生效。
- `.ani` 动画光标可列出并应用，但暂不支持逐帧预览。
