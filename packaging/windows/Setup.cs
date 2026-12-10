using System;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Windows.Forms;

internal static class Setup {
    [STAThread]
    static int Main(string[] args) {
        try {
            bool quiet = args.Length == 1 && args[0] == "/quiet";
            if (!quiet && MessageBox.Show("安装空管知识工作台到当前用户目录，并创建开始菜单快捷方式？", "空管知识工作台", MessageBoxButtons.OKCancel) != DialogResult.OK) return 0;
            string root = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "ATCWorkbench", "versions");
            Directory.CreateDirectory(root);
            // Each installation has its own complete payload; the shortcut is updated last.
            string app = Path.Combine(root, Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(app);
            using (var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream("payload"))
            using (var archive = new ZipArchive(stream, ZipArchiveMode.Read)) {
                foreach (var entry in archive.Entries) {
                    var path = Path.GetFullPath(Path.Combine(app, entry.FullName));
                    if (!path.StartsWith(app + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase)) throw new InvalidDataException();
                    Directory.CreateDirectory(Path.GetDirectoryName(path));
                    entry.ExtractToFile(path);
                }
            }
            string link = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), "空管知识工作台.lnk");
            dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
            dynamic shortcut = shell.CreateShortcut(link);
            shortcut.TargetPath = Path.Combine(app, "runtime", "python", "pythonw.exe");
            shortcut.Arguments = "-B \"" + Path.Combine(app, "launcher.py") + "\"";
            shortcut.WorkingDirectory = app;
            shortcut.Save();
            if (!quiet) MessageBox.Show("安装完成。请从开始菜单打开「空管知识工作台」。");
            return 0;
        } catch (Exception err) { MessageBox.Show(err.Message, "安装失败"); return 1; }
    }
}
