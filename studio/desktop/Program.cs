using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;
using Microsoft.Win32;
using System.Diagnostics;
using System.Net;
using System.Net.Sockets;
using System.Text.Json;

record Settings(string root, string python, int port, string token)
{
    public static readonly string Dir = AppContext.BaseDirectory;
    public static readonly string FileName = Path.Combine(Dir, "settings.json");
    public static readonly string Server = Path.Combine(Dir, "studio", "server.py");
    public string Url => $"http://127.0.0.1:{port}/{token}/";
    public static Settings Load()
    {
        var s = JsonSerializer.Deserialize<Settings>(File.ReadAllText(FileName));
        if (s == null || s.port is <1 or >65535 ||
            !System.Text.RegularExpressions.Regex.IsMatch(s.token, @"^[A-Za-z0-9_-]{20,128}$") ||
            !Directory.Exists(s.root) || !File.Exists(s.python) || !File.Exists(Server))
            throw new InvalidDataException();
        return s;
    }
}

static class Program
{
    [STAThread]
    static void Main(string[] args)
    {
        ApplicationConfiguration.Initialize();
        try
        {
            var cfg = Settings.Load();
            string key = @"Local\EssenceCanvas." + cfg.port;
            using var appLock = new Mutex(true,key,out bool owner);
            using var show = new EventWaitHandle(false, EventResetMode.AutoReset, key + ".Show");
            bool silent = args.Contains("--tray");
            if (!owner) { if (!silent) show.Set(); return; }
            using var main = new Canvas(cfg, show);
            main.Run(silent);
            appLock.ReleaseMutex();
        }
        catch(Exception ex)
        {
            MessageBox.Show("请检查本机 settings.json、项目目录和 Python 解释器。\n" + ex.GetType().Name,
                "本质思维画布无法启动",MessageBoxButtons.OK,MessageBoxIcon.Warning);
        }
    }
}

sealed class Canvas : ApplicationContext
{
    const string Title = "本质思维画布";
    const string RunKey = @"Software\Microsoft\Windows\CurrentVersion\Run";
    const string Entry = "EssenceCanvas";
    static string Startup => $"\"{Application.ExecutablePath}\" --tray";
    readonly Settings cfg;
    readonly EventWaitHandle signal;
    readonly HttpClient http = new(new HttpClientHandler { UseProxy = false, AllowAutoRedirect = false })
        { Timeout = TimeSpan.FromSeconds(5) };
    readonly Form win = new() { Text=Title, StartPosition=FormStartPosition.CenterScreen,
        Size=new Size(1100,800), MinimumSize=new Size(340,440), BackColor=Color.White };
    readonly Label state = new() { Dock=DockStyle.Fill, TextAlign=ContentAlignment.MiddleCenter,
        Text="正在连接本地画布…", ForeColor=Color.FromArgb(18,63,57) };
    readonly NotifyIcon tray = new();
    readonly ContextMenuStrip menu = new();
    readonly ToolStripMenuItem status = new("正在连接…") {Enabled=false};
    readonly ToolStripMenuItem startup = new("登录时自动启动");
    readonly System.Windows.Forms.Timer timer = new() {Interval=350};
    WebView2? view;
    Process? child;
    DateTime checkAt, retryAt;
    bool online, checking, loading, closing, exited, ready, retryPage;
    public Canvas(Settings cfg,EventWaitHandle signal)
    {
        this.cfg=cfg; this.signal=signal;
        win.Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        win.Controls.Add(state);
        win.FormClosing += (_,e)=>{
            if(e.CloseReason==CloseReason.UserClosing && !exited) {e.Cancel=true;win.Hide();}
            else Stop();
        };
        win.FormClosed += (_,_)=>ExitThread();
        menu.Items.Add(status);
        menu.Items.Add("打开画布",null,(_,_)=>ShowWindow());
        menu.Items.Add("在浏览器中打开",null,(_,_)=>{
            if(online) Process.Start(new ProcessStartInfo(cfg.Url){UseShellExecute=true});
            else ShowWindow();
        });
        menu.Items.Add("打开图稿目录",null,(_,_)=>Process.Start(new ProcessStartInfo(cfg.root){UseShellExecute=true}));
        menu.Items.Add(new ToolStripSeparator());
        menu.Items.Add(startup);
        menu.Opening += (_,_)=>startup.Checked=Enabled();
        startup.Click += (_,_)=>ToggleStartup();
        menu.Items.Add("重新连接",null,(_,_)=>{retryAt=default;checkAt=default;ShowWindow();});
        menu.Items.Add("退出画布",null,async (_,_)=>await Quit());
        tray.Icon=win.Icon; tray.ContextMenuStrip=menu; tray.Text=Title;
        tray.MouseClick+=(_,e)=>{if(e.Button==MouseButtons.Left) ShowWindow();};
        tray.Visible=true;
        timer.Tick+=async (_,_)=>{
            if(signal.WaitOne(0)) ShowWindow();
            if(!checking && !exited && DateTime.UtcNow>=checkAt) await Check();
        };
        Application.ApplicationExit+=OnExit;
    }
    void OnExit(object? sender,EventArgs e)=>Stop();
    public void Run(bool silent)
    {
        _=win.Handle;
        if(!silent) ShowWindow();
        timer.Start();
        Application.Run(this);
    }
    static bool Enabled()
    {
        using var key = Registry.CurrentUser.OpenSubKey(RunKey);
        return string.Equals(key?.GetValue(Entry) as string, Startup,StringComparison.OrdinalIgnoreCase);
    }
    void ToggleStartup()
    {
        try
        {
            using var key = Registry.CurrentUser.CreateSubKey(RunKey);
            if(Enabled()) key.DeleteValue(Entry,false);
            else if(key.GetValue(Entry)==null) key.SetValue(Entry,Startup);
            else throw new InvalidOperationException();
            startup.Checked=Enabled();
        }
        catch { MessageBox.Show("请检查当前用户的登录启动项，未覆盖已有的其他配置。",Title); }
    }
    void ShowWindow()
    {
        win.Show();
        if(win.WindowState==FormWindowState.Minimized) win.WindowState=FormWindowState.Normal;
        win.Activate();checkAt=default;
    }
    async Task Check()
    {
        checking=true;
        try
        {
            bool free=false;
            try
            {
                using var res=await http.GetAsync(cfg.Url+"project");
                if(!res.IsSuccessStatusCode) throw new InvalidDataException();
                using var doc=JsonDocument.Parse(await res.Content.ReadAsStringAsync());
                online=doc.RootElement.GetProperty("project").GetString()==new DirectoryInfo(cfg.root).Name;
            }
            catch(HttpRequestException ex) when (ex.InnerException is SocketException {SocketErrorCode:SocketError.ConnectionRefused})
            { online=false;free=true; }
            catch {online=false;}
            if(exited)return;
            if(!online && free && DateTime.UtcNow>=retryAt && (child==null || child.HasExited))
            {
                retryAt=DateTime.UtcNow.AddSeconds(8);
                var info=new ProcessStartInfo(cfg.python){CreateNoWindow=true,UseShellExecute=false,
                    WorkingDirectory=Settings.Dir,RedirectStandardOutput=true};
                foreach(var a in new[]{"-IB","-X","utf8",Settings.Server,"--config",Settings.FileName})
                    info.ArgumentList.Add(a);
                child?.Dispose();child=null;
                child=Process.Start(info);
                child?.BeginOutputReadLine();
            }
            status.Text=online?"本地服务已连接":free?"等待本地服务启动":"无法确认本地画布";
            tray.Text=Title+" · "+status.Text;
            if(!online)
                state.Text=free?"正在启动本地画布…":"无法连接原项目。请检查端口和项目配置。";
            else if(win.Visible && !loading && !ready) await LoadPage();
        }
        catch { status.Text=state.Text="启动失败，请检查 Python 和 WebView2。"; }
        finally
        {
            checking=false;
            checkAt=DateTime.UtcNow.AddSeconds(online?4:1.5);
        }
    }
    async Task LoadPage()
    {
        loading=true;
        try
        {
            if(view==null)
            {
                state.Text="正在打开画布…";
                var browser=new WebView2{Dock=DockStyle.Fill};
                win.Controls.Add(browser);
                try
                {
                    var env=await CoreWebView2Environment.CreateAsync(null,Path.Combine(Settings.Dir,"WebView"));
                    await browser.EnsureCoreWebView2Async(env);
                }
                catch { browser.Dispose();throw; }
                if(exited){browser.Dispose();return;}
                var core=browser.CoreWebView2;
                core.Settings.AreDevToolsEnabled=false;
                core.Settings.AreHostObjectsAllowed=false;
                core.Settings.IsWebMessageEnabled=false;
                core.Settings.IsZoomControlEnabled=false;
                core.NewWindowRequested+=(_,e)=>e.Handled=true;
                core.NavigationStarting+=(_,e)=>{
                    if(!e.Uri.StartsWith(cfg.Url,StringComparison.Ordinal))e.Cancel=true;
                };
                core.NavigationCompleted+=(_,e)=>{
                    if(exited)return;
                    ready=e.IsSuccess;retryPage=!ready;
                    if(ready)browser.BringToFront();
                    else {state.Text="本地页面未就绪，稍后自动重试。";state.BringToFront();}
                };
                view=browser;
                core.Navigate(cfg.Url);
            }
            else if(retryPage) {retryPage=false; view.CoreWebView2.Navigate(cfg.Url);}
        }
        finally {loading=false;}
    }
    async Task Quit()
    {
        if(closing || exited)return;
        closing=true;
        try
        {
            if(view!=null && ready)
            {
                bool unsaved=true;
                try
                {
                    unsaved=await view.ExecuteScriptAsync(
                        "document.querySelector('#sync')?.textContent.startsWith('已同步') && !Array.from(document.querySelectorAll('article textarea')).some(t=>t.value!==t.defaultValue)")!="true";
                }
                catch { }
                if(unsaved && MessageBox.Show("可能有未保存的画布或练习草稿。仍要退出吗？",
                    Title,MessageBoxButtons.YesNo,MessageBoxIcon.Warning,MessageBoxDefaultButton.Button2)!=DialogResult.Yes)return;
            }
            Stop();win.Close();ExitThread();
        }
        finally {closing=false;}
    }
    void Stop()
    {
        if(exited)return;
        exited=true;timer.Stop();tray.Visible=false;
        try { if(child is {HasExited:false})child.Kill(); } catch(InvalidOperationException){}
    }
    protected override void Dispose(bool disposing)
    {
        if(disposing)
        {
            Stop();Application.ApplicationExit-=OnExit;
            tray.Dispose();menu.Dispose();timer.Dispose();win.Dispose();child?.Dispose();http.Dispose();
        }
        base.Dispose(disposing);
    }
}
