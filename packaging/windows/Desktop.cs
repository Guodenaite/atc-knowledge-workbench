using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

internal static class Desktop {
    [STAThread]
    static int Main(string[] args) {
        if (args.Length != 2) return 2;
        Application.EnableVisualStyles();
        using (var form = new Form())
        using (var view = new WebView2()) {
            form.Text = "空管知识工作台";
            form.Width = 1180; form.Height = 820;
            form.StartPosition = FormStartPosition.CenterScreen;
            view.Dock = DockStyle.Fill; form.Controls.Add(view);
            form.Shown += async delegate {
                try {
                    var env = await CoreWebView2Environment.CreateAsync(null, args[1]);
                    await view.EnsureCoreWebView2Async(env);
                    view.CoreWebView2.NewWindowRequested += (sender,e) => {
                        e.Handled = true;
                        Uri dest;
                        if (Uri.TryCreate(e.Uri, UriKind.Absolute, out dest) && (dest.Scheme == "https" || dest.Scheme == "http"))
                            Process.Start(new ProcessStartInfo(dest.AbsoluteUri) { UseShellExecute = true });
                    };
                    view.CoreWebView2.Navigate(args[0]);
                } catch (Exception e) {
                    MessageBox.Show("请确认已安装 Microsoft Edge WebView2 Runtime。\n" + e.Message, "窗口启动失败");
                    Environment.ExitCode = 1; form.Close();
                }
            };
            Application.Run(form);
        }
        return Environment.ExitCode;
    }
}
