# 本质思维画布 · Windows 桌面版

## 使用

从桌面或开始菜单打开「本质思维画布」。首次打开会初始化 WebView2。点窗口右上角的关闭按钮会收起到托盘，再次点图标或从快捷方式打开即可继续。右键托盘图标可以开关「登录时自动启动」、在浏览器中打开、打开图稿目录、重新连接或退出。若托盘图标被系统折叠，可以从桌面再次打开窗口。

勾选「登录时自动启动」后，当前用户登录 Windows 会以 `--tray` 静默启动。只会在需要画布窗口时加载编辑器。取消勾选后，下次登录不再自动启动。若系统启动应用列表手动禁用了 EssenceCanvas，请先从 Windows 设置中重新启用。

图稿保存在原项目的 `.essence-canvas/canvas.json`，请勿在应用目录中找图稿。等页面出现「已同步」后再退出。学习页的文字草稿只在当前窗口内保留，退出、重启或刷新前请先导出笔记。

## 与其他宿主协作

同一个项目使用同一份图稿。DSH 的「协作画布」页和 Codex 的内置浏览器沿用原本的本地地址。若在系统启动时先恢复了一个连接失败的页面，等托盘显示「本地服务已连接」后再刷新。两个窗口同时修改发生版本冲突时，先导出本地稿，再载入新版核对。不要把本机访问地址或 settings.json 发给其他人。

Codex 通过 stdio 调用 MCP，与画布窗口共用数据。打开新会话后可用 `canvas_read` 检查图稿版本，写入时用该版本调用 `canvas_patch`。窗口可关闭。若 DSH 仍在运行，退出桌面应用后 DSH 可能继续提供本地服务。

## 重建

Windows x64 需要 .NET 8 桌面运行时、WebView2 和本地 Python。重建外壳还需要 .NET 8 SDK、PowerShell 和已构建的 studio/dist。进入 studio/desktop 后执行下列命令，替换最后一行的本机绑定路径。

~~~powershell
$out = Join-Path $env:LOCALAPPDATA 'EssenceCanvas-New'
./build.ps1 -OutputDirectory $out
python stage.py --output $out --binding "路径/到/dsh-essence-canvas/local.json"
~~~

新目录用作单独的暂存位置。stage.py 只复制应用所需的脚本、网页和本机绑定，不迁移图稿，不改注册表、快捷方式或宿主配置。重新绑定前请退出旧程序，备份本机设置。不要分发配置完成的目录。
