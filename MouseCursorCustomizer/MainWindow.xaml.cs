using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text.Json;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using Microsoft.Win32;

namespace MouseCursorCustomizer;

public partial class MainWindow : Window
{
    private sealed class CurFileItem
    {
        public required string Name { get; init; }
        public required string Path { get; init; }
        public override string ToString() => Name;
    }

    private sealed class TemplateItem
    {
        public required string Name { get; init; }
        public required string Dir { get; init; }
        public int Number { get; init; }
        public override string ToString() => Name;
    }

    // Registry cursor scheme: HKCU\Control Panel\Cursors value names (== role
    // file base names). Writing paths here + SPI_SETCURSORS makes Windows pick
    // the native size from our multi-resolution .cur at any pointer size.
    private const string CursorsRegPath = @"Control Panel\Cursors";

    private static readonly string[] RegistryRoles =
    {
        "Arrow", "Help", "AppStarting", "Wait", "Crosshair", "IBeam", "NWPen",
        "No", "SizeNS", "SizeWE", "SizeNWSE", "SizeNESW", "SizeAll", "UpArrow",
        "Hand", "Pin", "Person"
    };

    private static string BackupPath => Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
        "MouseCursorCustomizer", "cursors-backup.json");

    // Save the user's current cursor scheme once, before we overwrite it.
    private static void EnsureBackup()
    {
        if (File.Exists(BackupPath)) return;
        var d = new Dictionary<string, string?>();
        using (var key = Registry.CurrentUser.OpenSubKey(CursorsRegPath))
        {
            foreach (var role in RegistryRoles)
                d[role] = key?.GetValue(role) as string;
            d["(default)"] = key?.GetValue("") as string;
        }
        Directory.CreateDirectory(Path.GetDirectoryName(BackupPath)!);
        File.WriteAllText(BackupPath,
            JsonSerializer.Serialize(d, new JsonSerializerOptions { WriteIndented = true }));
    }

    private static void ReloadCursors() =>
        SystemParametersInfo(SPI_SETCURSORS, 0, IntPtr.Zero, 0);

    private const uint SPI_SETCURSORS = 0x0057;

    public MainWindow()
    {
        InitializeComponent();
        SetupCheckerboard();
        Loaded += (_, _) =>
        {
            RefreshFileList();
            RefreshTemplates();
            if (TemplateList.Items.Count > 0) TemplateList.SelectedIndex = 0;
        };
    }

    // ---------- 棋盘背景（显示透明区域） ----------
    private void SetupCheckerboard()
    {
        var group = new DrawingGroup();
        using (var dc = group.Open())
        {
            dc.DrawRectangle(Brushes.White, null, new Rect(0, 0, 16, 16));
            dc.DrawRectangle(new SolidColorBrush(Color.FromRgb(0xE8, 0xE8, 0xE8)), null, new Rect(0, 0, 8, 8));
            dc.DrawRectangle(new SolidColorBrush(Color.FromRgb(0xE8, 0xE8, 0xE8)), null, new Rect(8, 8, 8, 8));
        }
        var brush = new DrawingBrush(group)
        {
            TileMode = TileMode.Tile,
            Viewport = new Rect(0, 0, 16, 16),
            ViewportUnits = BrushMappingMode.Absolute
        };
        PreviewHost.Background = brush;
        TplPreviewHost.Background = brush;
    }

    // ---------- 目录与文件列表 ----------
    private void BrowseBtn_Click(object sender, RoutedEventArgs e)
    {
        var dlg = new OpenFolderDialog { Title = "选择光标所在目录" };
        try
        {
            if (Directory.Exists(DirBox.Text)) dlg.InitialDirectory = DirBox.Text;
        }
        catch { /* ignore */ }
        if (dlg.ShowDialog() == true)
        {
            DirBox.Text = dlg.FolderName;
            RefreshFileList();
        }
    }

    private void ReloadBtn_Click(object sender, RoutedEventArgs e) => RefreshFileList();

    private void RefreshFileList()
    {
        FileList.Items.Clear();
        PreviewPanel.Children.Clear();
        InfoText.Text = "未选择文件";
        ApplyBtn.IsEnabled = false;
        PreviewTitle.Text = "预览";

        string dir = DirBox.Text?.Trim() ?? "";
        if (!Directory.Exists(dir))
        {
            StatusBar.Text = $"目录不存在：{dir}";
            ListHeader.Text = "光标文件 (0)";
            return;
        }

        var files = new List<CurFileItem>();
        foreach (var ext in new[] { "*.cur", "*.ani" })
        {
            foreach (var p in Directory.EnumerateFiles(dir, ext, SearchOption.TopDirectoryOnly))
                files.Add(new CurFileItem { Name = Path.GetFileName(p), Path = p });
        }
        files.Sort((a, b) => string.Compare(a.Name, b.Name, StringComparison.OrdinalIgnoreCase));

        foreach (var f in files) FileList.Items.Add(f);
        ListHeader.Text = $"光标文件 ({files.Count})";
        StatusBar.Text = $"已加载 {files.Count} 个文件  —  {dir}";
    }

    // ---------- 选择与预览 ----------
    private void FileList_SelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        PreviewPanel.Children.Clear();
        ApplyBtn.IsEnabled = false;
        if (FileList.SelectedItem is not CurFileItem item)
        {
            InfoText.Text = "未选择文件";
            return;
        }

        PreviewTitle.Text = $"预览 — {item.Name}";
        if (item.Path.EndsWith(".ani", StringComparison.OrdinalIgnoreCase))
        {
            InfoText.Text = "动画光标 (.ani) 暂不支持预览，可直接应用。";
            ApplyBtn.IsEnabled = true;
            AddMessage("(.ani 动画光标不在此处预览)");
            return;
        }

        try
        {
            var images = CurParser.Load(item.Path);
            if (images.Count == 0)
            {
                InfoText.Text = "该文件不含图像。";
                return;
            }

            foreach (var img in images)
            {
                var bmp = img.ToBitmap();
                int display = Math.Clamp(img.Width, 16, 160);
                var image = new Image
                {
                    Source = bmp,
                    Width = display,
                    Height = display,
                    Stretch = Stretch.Uniform,
                    SnapsToDevicePixels = true,
                    HorizontalAlignment = HorizontalAlignment.Left,
                    Margin = new Thickness(0, 0, 0, 4)
                };
                RenderOptions.SetBitmapScalingMode(image, BitmapScalingMode.NearestNeighbor);

                var sizeText = new TextBlock
                {
                    Text = $"{img.Width}×{img.Height}    热点 ({img.HotX},{img.HotY})",
                    FontSize = 11,
                    Foreground = new SolidColorBrush(Color.FromRgb(0x66, 0x66, 0x66)),
                    Margin = new Thickness(0, 0, 0, 12)
                };
                PreviewPanel.Children.Add(image);
                PreviewPanel.Children.Add(sizeText);
            }

            var max = images[0];
            foreach (var im in images) if (im.Width > max.Width) max = im;

            InfoText.Text = $"共 {images.Count} 种尺寸，最大 {max.Width}×{max.Height}，热点 ({max.HotX},{max.HotY})";
            ApplyBtn.IsEnabled = true;
        }
        catch (Exception ex)
        {
            InfoText.Text = "解析失败：" + ex.Message;
            AddMessage("无法解析此文件：" + ex.Message);
        }
    }

    private void AddMessage(string text)
    {
        PreviewPanel.Children.Add(new TextBlock
        {
            Text = text,
            Foreground = new SolidColorBrush(Color.FromRgb(0x99, 0x44, 0x44)),
            Margin = new Thickness(0, 6, 0, 0)
        });
    }

    // ---------- 应用为系统指针（单个箭头，写入注册表方案以便随尺寸缩放） ----------
    private void ApplyBtn_Click(object sender, RoutedEventArgs e)
    {
        if (FileList.SelectedItem is not CurFileItem item) return;
        try
        {
            EnsureBackup();
            using (var key = Registry.CurrentUser.OpenSubKey(CursorsRegPath, writable: true))
            {
                if (key == null) throw new InvalidOperationException("无法打开光标注册表项");
                key.SetValue("Arrow", item.Path, RegistryValueKind.String);
            }
            ReloadCursors();
            StatusBar.Text = $"已将 {item.Name} 应用为系统箭头指针。";
        }
        catch (Exception ex)
        {
            StatusBar.Text = "应用失败：" + ex.Message;
        }
    }

    // ---------- 指针模板方案 ----------
    // 模板目录不一定在 exe 旁（模板较大，不复制进 bin），从 exe 所在目录
    // 逐级向上查找包含方案子目录的 templates 文件夹。
    private static string? _templatesDir;

    private static bool HasSchemes(string dir)
    {
        if (!Directory.Exists(dir)) return false;
        foreach (var sub in Directory.EnumerateDirectories(dir))
        {
            if (Directory.EnumerateFiles(sub, "*.cur").Any()) return true;
        }
        return false;
    }

    private static string TemplatesDir
    {
        get
        {
            if (_templatesDir != null) return _templatesDir;

            var beside = Path.Combine(AppContext.BaseDirectory, "templates");
            if (HasSchemes(beside)) return _templatesDir = beside;

            var di = new DirectoryInfo(AppContext.BaseDirectory);
            for (int i = 0; i < 8 && di != null; i++, di = di.Parent)
            {
                var c1 = Path.Combine(di.FullName, "templates");
                if (HasSchemes(c1)) return _templatesDir = c1;
                var c2 = Path.Combine(di.FullName, "MouseCursorCustomizer", "templates");
                if (HasSchemes(c2)) return _templatesDir = c2;
            }

            var cwd = Path.Combine(Environment.CurrentDirectory, "templates");
            if (HasSchemes(cwd)) return _templatesDir = cwd;

            return _templatesDir = beside;
        }
    }

    private void RefreshTemplates()
    {
        TemplateList.Items.Clear();
        TplPreviewPanel.Children.Clear();
        TplInfoText.Text = "未选择模板";
        ApplySchemeBtn.IsEnabled = false;

        if (!Directory.Exists(TemplatesDir))
        {
            TplHeader.Text = "模板方案 (0)";
            TplStatusBar.Text = $"未找到模板目录：{TemplatesDir}";
            return;
        }

        var dirs = new List<TemplateItem>();
        foreach (var d in Directory.EnumerateDirectories(TemplatesDir))
        {
            string folder = Path.GetFileName(d);
            string pretty = folder.Replace("_", " ");
            int num = 0;
            int.TryParse(folder.Split('_')[0], out num);
            dirs.Add(new TemplateItem { Name = pretty, Dir = d, Number = num });
        }
        dirs.Sort((a, b) => a.Number.CompareTo(b.Number));
        foreach (var t in dirs) TemplateList.Items.Add(t);
        TplHeader.Text = $"模板方案 ({dirs.Count})";
        TplStatusBar.Text = $"共 {dirs.Count} 套内置模板  —  {TemplatesDir}";
    }

    private void TemplateList_SelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        TplPreviewPanel.Children.Clear();
        ApplySchemeBtn.IsEnabled = false;
        if (TemplateList.SelectedItem is not TemplateItem tpl)
        {
            TplInfoText.Text = "未选择模板";
            return;
        }

        TplPreviewTitle.Text = $"模板预览 — {tpl.Name}";

        // 按固定顺序展示各角色
        string[] order =
        {
            "Arrow", "Help", "AppStarting", "Wait", "Crosshair", "IBeam",
            "NWPen", "Hand", "No", "Pin", "Person", "UpArrow",
            "SizeNS", "SizeWE", "SizeNWSE", "SizeNESW", "SizeAll"
        };

        int shown = 0;
        foreach (var role in order)
        {
            string path = Path.Combine(tpl.Dir, role + ".cur");
            if (!File.Exists(path)) continue;
            try
            {
                var images = CurParser.Load(path);
                if (images.Count == 0) continue;
                var big = images[0];
                foreach (var im in images) if (im.Width > big.Width) big = im;

                var cell = new StackPanel
                {
                    Width = 84,
                    Margin = new Thickness(0, 0, 8, 8),
                    HorizontalAlignment = HorizontalAlignment.Left
                };
                var image = new Image
                {
                    Source = big.ToBitmap(),
                    Width = 56,
                    Height = 56,
                    Stretch = Stretch.Uniform,
                    SnapsToDevicePixels = true
                };
                RenderOptions.SetBitmapScalingMode(image, BitmapScalingMode.NearestNeighbor);
                var label = new TextBlock
                {
                    Text = role,
                    FontSize = 11,
                    HorizontalAlignment = HorizontalAlignment.Center,
                    Foreground = new SolidColorBrush(Color.FromRgb(0x55, 0x55, 0x55)),
                    Margin = new Thickness(0, 2, 0, 0)
                };
                cell.Children.Add(image);
                cell.Children.Add(label);
                TplPreviewPanel.Children.Add(cell);
                shown++;
            }
            catch { /* skip a broken role */ }
        }

        TplInfoText.Text = $"包含 {shown} 个光标角色，可一键应用到系统。";
        ApplySchemeBtn.IsEnabled = shown > 0;
    }

    private void ApplySchemeBtn_Click(object sender, RoutedEventArgs e)
    {
        if (TemplateList.SelectedItem is not TemplateItem tpl) return;
        try
        {
            EnsureBackup();
            int applied = 0;
            using (var key = Registry.CurrentUser.OpenSubKey(CursorsRegPath, writable: true))
            {
                if (key == null) throw new InvalidOperationException("无法打开光标注册表项");
                foreach (var role in RegistryRoles)
                {
                    var file = Path.Combine(tpl.Dir, role + ".cur");
                    if (!File.Exists(file)) continue;
                    key.SetValue(role, file, RegistryValueKind.String);
                    applied++;
                }
                key.SetValue("", "MouseCursorCustomizer - " + tpl.Name,
                             RegistryValueKind.String);
            }
            ReloadCursors();
            TplStatusBar.Text = $"已应用模板“{tpl.Name}”：{applied} 个角色写入系统光标方案。" +
                                "放大指针时会优先选用对应的原生分辨率，保持清晰。";
        }
        catch (Exception ex)
        {
            TplStatusBar.Text = "应用失败：" + ex.Message;
        }
    }

    // ---------- 恢复系统默认 ----------
    private void RestoreBtn_Click(object sender, RoutedEventArgs e)
    {
        try
        {
            if (File.Exists(BackupPath))
            {
                var d = JsonSerializer.Deserialize<Dictionary<string, string?>>(
                    File.ReadAllText(BackupPath));
                using (var key = Registry.CurrentUser.OpenSubKey(CursorsRegPath, writable: true))
                {
                    if (key != null && d != null)
                    {
                        foreach (var kv in d)
                        {
                            if (kv.Value == null) continue;
                            if (kv.Key == "(default)")
                                key.SetValue("", kv.Value, RegistryValueKind.String);
                            else
                                key.SetValue(kv.Key, kv.Value, RegistryValueKind.String);
                        }
                    }
                }
                ReloadCursors();
                StatusBar.Text = "已恢复系统默认指针。";
                TplStatusBar.Text = "已恢复系统默认指针。";
            }
            else
            {
                ReloadCursors();
                StatusBar.Text = "已重新加载当前系统指针（无可恢复的备份）。";
                TplStatusBar.Text = "已重新加载当前系统指针（无可恢复的备份）。";
            }
        }
        catch (Exception ex)
        {
            StatusBar.Text = "恢复失败：" + ex.Message;
            TplStatusBar.Text = "恢复失败：" + ex.Message;
        }
    }

    private const uint OCR_NORMAL = 32512;

    [DllImport("user32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    private static extern IntPtr LoadCursorFromFile(string lpFileName);

    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool SystemParametersInfo(uint uiAction, uint uiParam, IntPtr pvParam, uint fWinIni);

    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool SetSystemCursor(IntPtr hcur, uint id);

    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool DestroyCursor(IntPtr hCursor);
}
