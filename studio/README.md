# 协作画布和项目隔离

下载并解压 essence-studio.zip。需要 Python 3.10+，打开画布无需 npm、网络和模型账户。Windows 双击 studio/Open-Studio.cmd，选择单个项目根。其他平台运行 python studio/server.py --root . --open。请保留服务窗口。点击“流程示例”生成可编辑的图，窄窗底栏可缩放和适配。项目状态读取同一根下的 .essence 快照，学习页可选例子、反例或独立测试，导出后交给陪练。没有快照时仍可画图。

## 用学习页练习画图

打开「学习」页签，或在本地画布地址末尾加上 `#learn` 后打开。可以替换练习材料，每行写一条关系，例如 `控制器 / 读取 / 配置`。最多 8 行，每项最多 24 个字符。预览只检查格式，点「添加到手绘画布」才会把关系追加到当前项目。图上的文字摘录不推断连接关系。

「内循环」用于核对证据和未知项。「外循环」用于换题练习，记录下次想自己完成的部分。两个区域均可选。刷新或关闭前点「导出我的笔记」，Markdown 会下载到浏览器的下载目录。分享前检查项目名、练习材料及笔记是否适合外发。

## 多项目与节点整理

完整套件参见 [双端安装](../INSTALL.md)。DSH 按当前登记的根目录选择，独立窗口可切换项目，切换前先确认已同步。新版整包安装的 Codex 按当前会话工作目录锁定项目，无参读取当前图。写入用刚读到的 ID 与版本。

~~~json
{"workspace":"替换成读取的标识","revision":0,"operations":[{"op":"upsert","id":"a","type":"rectangle","text":"读取"},{"op":"upsert","id":"b","type":"diamond","text":"成功？"},{"op":"upsert","id":"edge","type":"arrow","from":"a","to":"b"}]}
~~~

省略坐标时自动找空位。新节点碰撞时向下避让，明确需要重叠时可传 allowOverlap 为 true。旧节点更新保留位置。文字绑定容器，单独文本用 type 为 text，箭头先建两端。导入 Mermaid 后，框选整个简单流程，点底栏「整理选区」，Ctrl+Z 撤销。Agent 可按明确要求提交单项操作 {"op":"arrange","ids":["a","b"]}。请选完整连接分支。仅处理基础节点、文本和单向绑定箭头。锁定、旋转、画框内图元及特殊连线需手工处理。重排会拉直普通箭头，复杂图仍需复核交叉线和边标签。程序写入保留上一版 .bak，撤销按钮只针对本地编辑。

## DSH 本地桌面
在完整解压目录运行 python studio/connect.py --profile PROFILE --root PROJECT 预览，加 --apply 写入。PROFILE 为已有本机 desktop profile 目录，PROJECT 为单一可信项目。重启 DSH，在右侧新标签页或 Better Sidebar 的加号里选“协作画布”。该标签固定显示绑定项目，适合单人专用 profile，其他目录的会话不能调用本插件写工具。不要在多人、远程或共享 profile 安装，不要分享生成的 local.json 或客户端文件。宿主重装依赖可能清理本地插件。回退时关闭 DSH，恢复打印的补丁备份（保留后续其他编辑），移出 node_modules/dsh-essence-canvas。服务不可用时先双击独立入口，在 DSH 右栏浏览器打开控制台打印的本地地址。

## Codex 与其他 MCP 客户端
使用 stdio 命令 python -IB -X utf8 ABSOLUTE/studio/server.py --root PROJECT --mcp。Codex 可用 codex mcp add essence-canvas -- python -IB -X utf8 ABSOLUTE/studio/server.py --root PROJECT --mcp 注册。重开会话。该工具绑定固定项目，先确认项目再调用，避免全局配置指向私有工作区。浏览器与 MCP 必须选同一根。DSH 已提供同名原生工具，避免重复注册。

先 canvas_read，再 canvas_patch。示例参数如下。

~~~json
{"revision":0,"operations":[{"op":"upsert","id":"a","type":"text","text":"测试","x":100,"y":100}]}
~~~

用同一 ID 局部修改，remove 删除。冲突先导出本地稿，再载入对方版本手动合并。非实时多人合并。手绘线可读取，自动修改支持基础形状、线、箭头和文本，不提供手写 OCR。数据在项目 .essence-canvas 目录，保留上一版 bak。请忽略该目录，不提交仓库。服务仅监听 loopback，使用随机路径。离线版限制外链嵌入。

## 项目边界
使用独立项目根。执行 python scope.py PROJECT --project demo --epoch r1 --allow src/list.yaml --allow report.md --pin check.py --pin controls.json。默认只预览并清点根 KANBAN.json，重复参数列完整的文件或产物路径。先独立确认脚本版本、入口及正反样本，用另一条证据验证预期。确认后加 --apply。工具固定文件摘要，不执行未知脚本，不证明其逻辑。第一次提交之前配置，规则与结果分开，验收 paths 包含 pins。禁止在使用期间编辑策略。切换项目或批次使用新根目录，旧卡和会话留在原处。白名单约束 essence_project 的材料和验收登记，无法限制通用 Shell 或第三方插件。旧项目未配置时保持兼容。

画布从源码构建可在 studio 内执行 npm ci --ignore-scripts 和 node build.mjs，再执行 python pack.py。

## 侧栏全景（本地试用）

选择「全景」或在本机工作区地址后加 #evolution。每个项目在 .essence-canvas/evolution.json 保存自己的图谱、提案与审阅。原稿 canvas.json 独立存放。手绘页点击「总图」可创建或定位一张原生 Excalidraw 总图。已有其他手稿时，确认后才会在下方追加。重复定位不重建布局。图中实线表示分支归属，选中节点会突出关联，右侧可查依据、历史和待审。用「＋ 节点」新增关联节点，用画笔自由批注。手绘文字可在右侧「从手绘取词」预览后提交。反向「同步到手绘」只更新选中的节点，覆盖手改文字前需要确认。迁层后保留原来的手绘位置和连接，请复核连线。导出记录含项目内容，请留在可信位置。

全景只读项目最近一次刷新留下的 resume.json 和 project.json，以及最近一次纠正信号指针。窗口可见时每 3.5 秒核对本地文件版本。项目重新验收、变更未登记、路线复审等会投影到对应节点。纠正关键词只提供线索，任意对话不会被后台读取。未被宿主捕获的内容由人或 Agent 提交观察。已确认失效只代表该项审阅范围，不会自动改写规范或撤销项目授权。

Agent 使用 canvas_read 和 canvas_patch。先读后写，始终回传同一 workspace、view 与 revision。默认 drawing 可用单条 diagram 操作，nodes 中写 id、text，edges 中写 from、to。也可以用 upsert/remove/arrange 分批修订。覆盖前确认对象与边界，禁止将顺序当作依赖。手绘可撤回最后一批 Agent 写入，后续已改动时不能覆盖。

全景操作两端均传 view=evolution。新观察例子为 {"op":"observe","node":"judge","kind":"偏差","title":"检查器误判","reason":"正例未过，先验证检查器"}。跨节点提案用 upsert，id 为节点 ID，node 为完整节点对象，关联只指向已有节点，reason 写依据。Agent 无权代为确认。人在「待审」中查看差异后可确认、排除或待复查。审阅提案时核对原版本。来源改变后重新审阅。记录最多 400 项，修订历史保留最近 150 条。工具关闭、只读和版本冲突均不得绕过。
