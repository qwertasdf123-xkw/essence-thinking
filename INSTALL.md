# 安装和迁移

需要 Python 3.11+、本机可信项目和对应宿主。示例目录请替换成已存在的绝对路径。升级前退出目标宿主，备份 profile、项目隐藏目录和 Codex 配置。手动挂载的旧插件先看下方旧安装说明。不要把本机绑定、访问令牌或个人图稿提交仓库。

## DSH 0.3.0-RC.1 Web

下载发布附件 essence-suite.tgz 到本地。已安装 dsh-kanban 时从首条命令中去掉对应包名。没有公网时可用已下载的看板 tgz 绝对路径，pnpm 仍可能需要依赖缓存。

~~~powershell
dsh plugin --profile web add dsh-kanban@0.2.14 "D:/packages/essence-suite.tgz"
dsh plugin --profile web exec essence-suite --root "D:/A/demo" --apply
dsh plugin --profile web exec essence-suite --root "D:/B/demo" --apply
dsh web
~~~

每个项目执行一次 exec，去掉 --apply 可预览。安装、重装或升级包后重新执行 exec 以生成本机入口。可用 ESSENCE_PYTHON 指定 Python 解释器。包必须留在原下载路径供 pnpm 重装。侧边栏打开“协作画布”，选择与登记根目录相同的本地会话。新项目登记后刷新页面。未知根、子目录和远程会话不自动继承绑定。目录同名时用短 ID 区分。项目图稿存于各自 .essence-canvas，状态存于 .essence，项目 Skill 放在 .dsh/skills。无需改父目录。

## Codex

下载 essence-suite.zip，解压到长期保留的独立目录。在解压目录运行，首次需要 Codex CLI。

~~~powershell
python studio/setup_codex.py --root "D:/A/demo" --apply
python studio/setup_codex.py --root "D:/B/demo" --apply
codex mcp get essence-canvas
~~~

脚本登记项目级 .agents/skills 和用户级 MCP，已有不同服务时默认停止。核对旧绑定后可以追加 --replace，备份 config.toml 再替换同名服务。重启 Codex 后保留解压目录。独立画布用安装器打印的 --open 命令打开。两端登记同一目录即可读写同一图稿。默认各自保留项目列表，若希望共享列表，两次安装都加 --binding 指向已有的 DSH binding.json。DSH 运行中可直接用 DSH 的画布，不要在同一端口重复启动。

MCP 多项目模式先调用 canvas_read 获取登记根，匹配当前项目再带 workspace 读取。修改时传回该 workspace 和 revision。明确授权的 MCP 客户端能访问所有已登记根，按项目区分用于防止误写，涉及不同用户或信任等级时请分开宿主与系统账户。Codex 这里提供 MCP 与独立窗口，未注册原生侧栏。

## 旧单项目与 SHIM

以前的 binding.json 保留原有端口、令牌和首个根目录。首次增加项目时生成 binding.before-multi.json。回退时先停服务，备份新清单并恢复该文件，保留所有原图。DSH 的清单在 DSH_HOME/essence-local/PROFILE，默认 DSH_HOME 是用户目录下的 .dsh。Codex 默认为 CODEX_HOME/essence-local。

内网 SHIM 请先按项目导出单张 canvas.json 或 .excalidraw。可读带 scene 字段的 JSON，迁移元素、内嵌文件和已有版本，不复制运行参数、视口、脚本或旧记录。先预览再应用，建议先迁移再打开空画布。完成后分别在两端登记项目。

~~~powershell
python studio/workspaces.py --root "D:/B/demo" --shim "D:/exports/B.excalidraw"
python studio/workspaces.py --root "D:/B/demo" --shim "D:/exports/B.excalidraw" --apply
~~~

相同内容跳过，已有不同内容停止，源文件不改。回退图稿时先停服务，保留目标目录中新增的 canvas.json 到其他位置，再切回原图。不能直接导入 .cmd、.js、SVG 或整套 SHIM。请在本地确认映射和图片是否齐全。

## DSH 用 ZIP 安装

下载 essence-suite.zip，解压到独立目录。需要 Python 3.11+ 和已初始化的本机 DSH。停止目标 profile 后安装。在解压目录运行以下命令，项目参数指向实际工作目录。默认预览，加 --apply 才执行。

~~~powershell
python studio/setup_dsh.py --profile web --root "D:/Agent Workspace/Project" --apply
dsh web
~~~

脚本内部按需调用 dsh plugin --profile web add dsh-kanban@0.2.14 和 dsh plugin --profile web add 本地生成的插件压缩包。已在 bundles 注册的看板复用。内网可追加 --kanban "D:/packages/dsh-kanban-0.2.14.tgz" 指向可信离线包，pnpm 仍可能需要缓存的依赖。服务仅适用于单人本机 profile。不要将绑定后的 profile 或生成的 tgz 分发给别人，其中含本机地址、路径及访问令牌。不要用共享网络暴露 DSH。

打开对应项目会话，右侧新标签 → 协作画布 → 流程示例。再次用新根执行命令即可登记第二个项目。不必改动父目录，不要求三仓、特定批次或范围配置。

## Desktop 与旧安装

RC.1 的 dsh plugin 命令拒绝 desktop。先在桌面插件管理中安装 dsh-kanban，然后将以上 --profile web 改成 --profile desktop。脚本生成本机专用 tgz 并放置项目 Skill，须通过支持本地压缩包的桌面插件管理导入该 tgz。桌面端未实测。若管理器不接受本地包，可按 studio/README.md 使用独立入口。不要同时启用旧版和整包。

手工安装 rc.16 的旧配置不会被自动覆盖。保留旧配置时，可以继续用原安装方式。要迁移，先退出宿主并备份 profile 与项目 .dsh，在 profile 的 cordis.patch.yml 仅移除旧的 essence-watch 和 essence-canvas 插入块，保留其他修改，移出手工复制的 node_modules/dsh-essence-canvas 后再安装。Web 卸载用 dsh plugin --profile web remove dsh-essence-canvas；看板独立保留。历史项目与图稿不会自动删除。

## 选配同级目录复用

~~~powershell
python shared.py "../Project" --source "../Shared" --take scripts/check.py --take docs/rules.md --apply
python shared.py "../Project"
~~~

示意路径以解压目录的相对位置为准，也可以用绝对目录。只复制指定文件和需要自行列出的依赖，副本按内容编号，新版保留旧版。只在可信工作区运行核对命令，它会按本机 manifest 路径重新读源。不要上传 .essence-imports。若启用 scope.py，在首次登记前用 --pin 指定打印的副本路径。新源有变化时先复核再决定是否换用，禁止自动改写旧项目。图稿和状态保存在各自项目内。

## 外部 Wiki 作为依据

授权的本地文档可以来自其他目录。优先只读，需要固定副本时执行下例。省略 --apply 可预览。

~~~powershell
python shared.py "D:/B/demo" --wiki "D:/Docs/Wiki" --take business/flow.md --apply
~~~

在已有项目中，将输出的项目相对路径用 essence_project 的 base、why、paths 登记。无需为一份依据改目标、混用 rules 与 delta，或把来源目录建成项目。既有范围约束仍生效。流程相邻只说明顺序，验证依赖要找产物、输入参数或实际读取记录。
