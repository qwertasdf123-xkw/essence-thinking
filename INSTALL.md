# 安装和迁移

需要 Python 3.11+、本机可信项目和对应宿主。示例目录请替换成已存在的绝对路径。升级前退出目标宿主，备份 profile、项目隐藏目录和 Codex 配置。手动挂载的旧插件先看下方旧安装说明。不要把本机绑定、访问令牌或个人图稿提交仓库。

## rc.27 宿主能力

无需更换记忆或浏览器产品。按[接口说明](essence-thinking/plugins/system-prompt/PLUGIN.md)接入可信宿主时，在工具、用户或权限变化后重新生成。现有安装不会自动获得权限。回退请成套使用旧版 Skill 与插件，重启会话并由宿主继续限制访问。

## rc.26 证据复核

沿用 rc.25 数据布局。同步更新 Skill 和插件，重启会话。重查已有问题时，按[探索与纠偏](essence-thinking/references/inquiry.md)提交一次复查请求。

## rc.25 多看板计划

沿用 rc.24 的数据布局。一起升级 Skill 和 DSH 套件，重启会话。已打开的会话发现首个命名板后，需要重新选板。正在处理默认板变更的会话保留 default 归属。Codex 的多板只读计划、额度输入和宿主恢复流程见[项目协议](essence-thinking/references/project.md)。

开发者可选运行本机集成测试。将 DSH_PACKAGE 设为已安装的 @deepseek-ai/dsh/package.json 绝对路径，TEST_PYTHON 设为 Python 可执行文件绝对路径，执行 `node tests/dsh-services.mjs`。测试使用临时会话和合成压缩事件，不调用在线模型。

## rc.24 同目录多看板

保留现有 .essence 目录，升级时一起更新 Skill、宿主插件和侧窗。旧记录仍是 default。首次使用命名看板前应停止旧版写入者。DSH 先调用 essence_project(view="boards")，再单独传 board="alpha" 选板。Codex 使用 board.py --workspace W --list-boards，然后显式传 --board alpha。详见[项目协议](essence-thinking/references/project.md)。

## rc.23 可编辑指令

已安装原生套件后，在实际项目中选择一次性写入全局和项目指令。示例使用 web profile。先预览，确认路径和内容后执行第二行。

```sh
dsh plugin --profile web exec essence-suite --root "D:/work/demo" --instructions both
dsh plugin --profile web exec essence-suite --root "D:/work/demo" --instructions both --apply
```

也可以从 ZIP 解压目录运行 `python studio/setup_dsh.py --root "D:/work/demo" --instructions both --apply`。只配置个人全局或当前项目可将 both 换成 global 或 project。默认全局位置为 ~/.dsh/AGENTS.md，按 DSH_HOME 调整。项目位置为项目根 AGENTS.md，其他兼容宿主也可能读取。现有文字保留。重复安装会保留块内人工修改，移除所选标记块可加 --remove --apply。新会话核对实际加载结果。详见 [指令生成](essence-thinking/plugins/system-prompt/PLUGIN.md)、[Wiki](essence-thinking/references/wiki.md) 与[网页清单](essence-thinking/plugins/browser-map/PLUGIN.md)。

## rc.22 的独立复核与手绘总图

沿用原安装入口。只更新 Skill 可用 essence-thinking.skill。DSH 用 essence-suite.tgz，Codex 与离线安装用 essence-suite.zip。完整包增加全景与手绘总图，桌面启动器仍为单独源码。手绘页点「总图」，旧手稿确认后才追加。已有项目保留自己的知识和审阅。详见 [画布说明](studio/README.md)。

按需复核无需新增配置或必填字段。提交结果后可能出现一次同源风险提示，核对证据来源后再判断是否需要补样。提示本身不判定对错。

## rc.21 的项目调谐

沿用原安装方式。要启用自动检查需更新 DSH 原生套件，重新启动已登记目录的本地会话。只替换 SKILL.md 或仅安装画布 MCP 不会安装 DSH 的会话钩子。旧项目首次识别到明确变更时才添加 pendingChanges。升级前备份，避免新旧插件同时写一个项目，降级前先核对未决变更。

- 已登记项目遇到“改为”“改用”等明确替换信号时，先标记待核对。常见提问、假设和只读讨论不触发。自然语言识别可能漏判或误判。工具会核对版本、变更和证据，无法证明 Agent 准确理解了业务语义。
- 项目状态只新增变更摘要标识、基线版本和局部变更标志。DSH 原会话仍保存正常对话和恢复消息。压缩时尽量恢复原文节选，重启时仅尝试匹配同会话最近 256 条事件。没有原文就保留未决。处理方法见 [项目恢复](essence-thinking/references/project.md)。
- 待核对期间拦截 DSH 常用文件编辑工具和项目验收。托管卡在轮末同步。会话支持 inject 且本次变更未解决时，最多追加一次纠偏请求，可能消耗一次续答及相关工具调用。无后台轮询。独立 Shell、外部程序、其他宿主和普通口头声明不受该钩子控制。
- 热路径短暂复用文件摘要，进入新轮、压缩恢复、验收和轮末重新查验。方法对照与路线复审最多回看最近 64 条历史，每次派生视图共用 64 个文件、8 MiB 的历史核对预算。未能确认的旧样本不计入当前经验。原件仍在历史中。

## rc.20 的工作区与升级

画布顶部下拉框可切换已登记项目。DSH 中切到别的图后，用「返回会话」回到当前目录。切图只影响手动查看和编辑。Agent 画布工具与托管卡仍绑定当前会话目录。未绑定时可手动打开已登记的图，Agent 用 essence_workspace 核对当前目录、会话起始目录与已登记根。需要时在下文安装命令中登记实际项目，禁止把未登记的子目录默认映射到父项目。

每张图有「Agent 关闭 / 只读 / 读写」选择器，默认兼容旧版读写。两个宿主的新版画布工具共用 .essence-canvas/agent.json。此开关不会限制独立 Shell、其他插件或用户手动操作。旧版 MCP 服务需一起升级。DSH 会话启动目录和当前目录不同期间，使用 essence_project 维护托管卡，避免直接调用仍使用启动目录的上游看板工具。

Agent 在一次对话中反复压缩后会收到当前项目摘要。原始决定仍由项目保存，未登记的讨论不能从摘要中完整重建。无参 essence_project 恢复，单项修改示例为 {"key":"method","value":"按实际输入输出核对关系","why":"用户已确认"}。多阶段新增约束另给 targets，填实际验收 ID。旧的批量事件仍兼容。

每个宿主只保留一个活动 Skill。升级时完整的旧代码会按内容存入 .essence/archives/skills 下的 ZIP。历史散落备份可用以下命令预览，在旧宿主退出、确认预览内容后追加 --apply。只处理安装器生成的 previous- 或 before-essence- 目录，校验压缩包后移除已归档副本。含链接、知识目录或无法识别的目录留在原处。恢复时先保留当前 Skill，再从所选 ZIP 解压到对应宿主的 skills/essence-thinking 目录。请勿提交项目归档。

~~~powershell
dsh plugin --profile web exec essence-suite --root "D:/A/demo" --collect-backups
python skill_store.py --root "D:/A/demo"
~~~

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

Codex 安装器配置 --current-only。MCP 按进程工作目录匹配当前已登记项目，切换项目请打开对应目录的新会话。canvas_read 无参读取当前图，修改时回传 workspace 和 revision。不会因模型指定其他有效 ID 而切换。若宿主启动 MCP 的目录与登记根不符，工具拒绝访问。单独自建的通用 MCP 模式（未传 --current-only 且没有 Codex 线程元数据）保留旧版多项目列表。不要在不同信任等级之间共享宿主和系统账户。Codex 这里提供 MCP 与独立窗口，未注册原生侧栏。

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
