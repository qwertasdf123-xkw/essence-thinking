# 长项目的决策、理解与验收

## DSH 项目入口（优先于下文所有 Python 和手工看板示例）

工具列表有 essence_project 时，项目状态只用这个工具，无需 Shell、脚本、board_add 或另建看板。首次先读指定材料。确认的方法及替代原因当轮登记。无参恢复，当前生效决定优先于历史总结。压缩后如已注入同版决定且信息完整，直接续做。有截断、冲突、待确认变更或版本变化时先重新读取，重新核对受影响的原文。修改单条决定用 essence_project 的 key、value、why 三项，不要再拼 event。多阶段新增约束再给 targets 验收 ID 数组。版本冲突重新核对，禁止盲重试。检查原文，状态记录只作线索。普通单步任务不建项目。
### 按影响恢复和复核经验

无参返回当前摘要。more=true 表示省略，不能据此判断某项约束不存在。先查相关 ID，跨项目规范或全局改动需读完相关依赖。view 选 rules、tests、issues、paths 或 route，focus 为精确 ID，page 从 0 起，more 为真时续页。长值以 offset 顺序拼接 fragment 再解析 JSON。跨页 version 变化时重读。impact 只覆盖已登记依赖，count 超过列出的 tests 时查 tests。兼容调用方可显式取 full。只读讨论仅使用受限快照。

用 view=history、focus=method 回查历次旧值。revision 是替换发生的版本号。依据当前原文逐段判断，确实可迁移才保留，已有反证则弃用，未知先留在历史。示例 event 如下，提交时序列化为字符串。

```json
{"base":2,"why":"按独立样本复核适用范围","historyReview":[{"revision":2,"key":"method","fragment":"核对输入","action":"keep","scope":"导入测试","paths":["sample.txt"]},{"revision":2,"key":"method","fragment":"一律跳过复核","action":"drop"}]}
```

view=reviews 查看状态，query 单独查历史经验。keep 记录复核者给出的范围和证据指纹，只提供参考。文件指纹只能检查文件变化，仍需读原文判断是否支持结论。改目标、改同一决定或依据变化时先复核。drop 排除该原文片段，保留审计记录。受限批次禁止跨批次召回。要调整现行规则需另行提交决定。


遇到 pendingChanges，按用户原话与生效决定的差异处理。先确认对象、范围和变化。当前会话仍有原话时直接用 key、value、why。跨会话或同时有多条未决事项时，每次只解决一项，提交 event 如 {"base":3,"resolveChange":"返回的待核对ID","why":"用户明确更换关系判断方法","rules":{"method":"依据实际读写确定依赖"}}。若核实原决定已经满足要求，单独提交 {"base":3,"resolveChange":"返回的待核对ID","why":"原文只要求重新画图，现行 method 已限定实际读写"}。不确定时仅询问缺失的决定，禁止编造依据来解除限制。

更新后回读对应键，检查目标和无关约束未被改写。recheck 会区分依据内容改变、要求或依赖改变、依据不可读。按 tests 查看下游影响，单独提交有证据的 results。旧记录继续留在历史中。历史样本文件被覆盖、不可读取或超出核对预算时，不能再用来支持路线或方法晋升。对照实验需要保留各轮独立的原始文件。

首版 event 例子（替换为真实内容）：{"base":0,"why":"用户确认","rules":{"goal":"目标","scope":"范围","format":"交付格式"},"paths":["依据.md"],"next":"下一步"}。同一约束始终沿用同一个英文 ID。使用批量 event 时只传改动的键，base 取当前 version，讨论不提交。paths 仅在回读确认后登记。更新后复读当前规则并修订受影响的交付物。发现冲突要主动说明，未解决前不能报通过。当前页、历史、托管 Wiki 和看板自动派生。
建立多阶段验收或改变依赖才用完整 delta。验收另交 results。简版默认验收 ID 为 delivery。完成时提交 results，独立证据不足保留待验。不要把讨论、旧摘要或自动生成的页面当作独立证据。


## 谁维护，何时恢复
本协议由启用本 Skill 的 Agent 执行。每次新消息先判断是否改变目标、约束、术语含义、材料定位、验收、已确认前提或交付物。只有实质变化才写增量，讨论选项不得擅自记为决定。用户明确纠正优先，更新后检查受影响的工作。无需用户手填。长任务可简报“本轮变更、失效项、仍有效项、下一次回查”。不向外部看板写入。

新会话、压缩后、阶段切换、用户说“现在做”、指标反常、结果交付前，先从本地状态恢复目标与本阶段前提。没有状态时先重建可见决定，不可见的旧约定先查获准文件，仍缺时只询问影响执行的部分。同目录不同目标可使用命名看板，授权或材料边界不同时使用独立工作区。只读时不写，明确哪些内容下次可能无法恢复。

## 探查先于方案
1. 写明最终用户能做到什么，以及哪些表面改进仍算失败。区分强制要求、可修改范式、原料、已确定目标结构和自行提出的假设。来源不能自行升级为标准，偏好不能覆盖硬约束。
2. 选一个贯穿实例，从输入、处理、分支到可观察结果回读原始材料。分别解释材料的用途、运作机制、失效边界。用一个反例推翻或限定自己的初始归纳。对已有比较报告，先挑会影响决定的判断回查两侧原文，记录遗漏或冲突。无法回查则保留缺口。
3. 分别判定来源质量、目标设计、整合成果和最终使用效果。只建立任务确需的阶段，允许互不依赖的前置检查并行推理，遵守原任务串行约束。把各方有价值的差异追到交付物位置，逐项注明采用、改造、舍弃及依据。结构数和局部指标只作约束或诊断。
4. 在实施前先定可观察成功条件、能骗过指标的负例与复查入口。若决定依赖未核前提，按项目规则补齐或确认，不自行越过。核验时从交付物反查原始目标、原文和实际运行结果，主动查找遗漏。生成物与其摘要不互为独立证明。

## 同目录的多个项目

一个根目录可以存放多个目标、验收、待办和 Wiki。原项目 ID 为 default，路径不变。命名看板保存在 W/.essence/boards/ID/。ID 首位为小写英文字母或数字，余下还允许下划线或连字符，最长 40 位，避开系统保留名。工作区的依据路径、批次授权、手绘和全景仍共享。需要不同访问权限时分开工作区。禁止把其他看板的快照或托管卡当作独立证据。

- DSH 用 `essence_project(view="boards")` 列举 ID，单独传 board="alpha" 选择。若尚无记录，首次提交后建板。写入示例为 essence_project(board="alpha",key="goal",value="读者可独立复现实验",why="用户确认")。显式选板后每次写入都要带相同 ID。读当前板可省略。切板前完成本轮同步，先解决当前会话待确认的变更。新会话和重启后重新选择。view=plan 查 ready 与 waiting。讨论时只读快照。
- 宿主仍用一份 KANBAN.json。托管卡使用独立标签、看板名称前缀和本板 Wiki 回链。侧窗的选择不改变 Agent 的写入目标。练习草稿只在页面存续期间按板保留。
- Codex 先列举，再在每条命令显式指定看板。新板用下文首版 delta 事件，原始依据仍相对于 W。strategy.py 的 --project 指向所选板的 project.json。受限批次由 essence_project 校验原文清单。

~~~sh
python plugins/task-strategy/scripts/board.py --workspace W --list-boards
python plugins/task-strategy/scripts/board.py --workspace W --board alpha --event change.json
python plugins/task-strategy/scripts/board.py --workspace W --board alpha --plan
python plugins/task-strategy/scripts/board.py --workspace W --board alpha --refresh --check
~~~

### 同目录的多个待办

在 Codex 中可指定多个已登记看板，按输入次序轮流取每板一项，直到列完。未选中的看板不参与。示例从标准输入读取下节的 JSON。

~~~sh
python plugins/task-strategy/scripts/board.py --workspace W --plan --boards alpha beta --runtime -
~~~

每条 ready 都有 board、version、id、expected 和 reject。同名待办按这三个标识定位。boards 中可查每板的等待原因。只读计划不锁定任务。派发前按单板重读，确认版本、依据和依赖仍有效。提交结果必须使用 --board 和相应 base。共享文件可能互相影响，写入冲突时串行执行。跨板依赖需由宿主核对。

最近 64 条修订内，同一验收连续两次失败，且目标与依赖签名、文件摘要、观测、反例、独立核对和数值对照均相同时，暂停该项。无关待办仍可执行。新的文件内容会触发重验，独立新观察可另交 results。单次失败不会成为全局规则。

### 能力与额度

计划从已登记验收派生。只有前提满足的验收进入 ready，缺前提的项目进入 waiting。上游失败或证据改变时先回查，保留旧结果作对照。计划只给建议。宿主按授权实际执行，完成后独立核验并另交 results。ready 为空时查看 mode 和阻塞原因。

Codex 可用 --plan --runtime - 从标准输入传入本次实际可用的模型、能力和工具。以下 ID 为示例，请先查询宿主并替换。模型按给定偏好顺序取能力匹配的首项。界面复核选 visual，最终验收、失败与重验选 reasoning，其他步骤选 coding。模型缺失时返回 null，沿用当前会话。工具候选需要另行核对权限。DSH 的 view=plan 只读取可见工具名。计划不会自行切换模型、启动子任务或联网。

~~~json
{"models":{"model-a":["coding"],"model-b":["reasoning","visual"]},"tools":["exec_command","view_image"],"remaining":[64,75]}
~~~

remaining 填各额度窗口的剩余百分比。任一低于 10 时只返回 wait 和空的 ready。宿主等重置后重新查询额度，再恢复看板。缺少额度数据时 quotaChecked 为 false，不代表额度充足。

也可用 usage 代替 remaining，传入 get_usage_limits 的 ordinaryUsageAllowed 和 rateLimitsByLimitId.codex，旧宿主可用 rateLimits。只传必要字段，不保存账户标识。下例两个窗口均低于阈值，返回 wait、空 ready 和较晚的 retryAt（Unix 秒）。没有可用窗口或宿主明确禁止使用时等待。窗口缺少重置时间时不猜测恢复时刻。

~~~json
{"usage":{"ordinaryUsageAllowed":true,"rateLimitsByLimitId":{"codex":{"primary":{"usedPercent":91,"resetsAt":2000000100},"secondary":{"usedPercent":95,"resetsAt":2000000200}}}}}
~~~

宿主在开工和重任务前查询。等待前仅记录看板 ID、版本和未完成项。用宿主定时等待，缺时间时稍后重查。醒来先重新查询额度，再重新生成计划。命令本身不会驻留、消费重置券或替宿主调用模型。

## 本地工作方式
从 Skill 根目录运行，W 表示获准的项目目录。单写者，.essence/project.json 为事实记录，.essence/board.md 为派生视图。查看模式动态检查已登记文件的内容变化，旧 Markdown 可能过时。命名看板在下述独立目录保存同名文件。不要把敏感正文、完整聊天、凭据或内部推理写入。仅保存必要结论和本地依据位置。
```
python plugins/task-strategy/scripts/board.py --workspace W --event change.json
python plugins/task-strategy/scripts/board.py --workspace W --focus ready
python plugins/task-strategy/scripts/board.py --workspace W --refresh --check
```
首次事件示例，后续 base 为当前版本号。项目路由调用 strategy.py 时附 --project W/.essence/project.json，更新后重编译。非项目任务沿用 context.md。--review-claims 用于核对结论，不能替代阶段验收。
```json
{"base":0,"why":"用户确定交付条件","delta":{"g":{"kind":"goal","text":"读者能从实例复现结果","anchor":"t1"},"ready":{"kind":"test","text":"实际复现","anchor":"t2","final":true,"depends":[],"probe":"核对指南与独立执行日志","expected":"全新环境按指南复现","reject":"已有缓存导致假成功"}}}
```
按 context.md 使用 replaces、reason 和新 anchor 更新单项。明确撤销用 retired=true。每个 test 的 depends 引用必要约束、用途、待解问题或其他测试；最终验收用 final=true 并直接或间接覆盖全部子项。目标自动影响所有验收。question 和 assumption 不能当作已满足条件，若确认后转为 constraint 或合适的 test，重新检查依赖。暂时无法回答的问题只阻塞直接与间接依赖项。未登记的依赖无法自动发现。

另行提交核验结果。以下仅示意格式，必须替换为实际观察。paths 相对于 W，登记会影响结论的原始依据、产物和独立核验记录。不要引用会随每次写入变化的看板本身。大文件优先用可独立核对的不可变清单，并自行检查清单是否过期。
```json
{"base":1,"why":"独立复现实验","results":{"ready":{"paths":["guide.md","run.log"],"locator":"指南第 2 节与运行日志第 8 行","mechanism":"按指南从输入生成输出","boundary":"仅 Linux","observed":"新环境产物与预期一致","counter_result":"去掉缓存仍成功","independent":"独立运行记录与预先保存的期望值比较","passed":true}}}
```
先提交上游结果，再单独核对下游。失败如实填 false。补证时若原结果已通过而需纠正，先修订对应 test 并注明原因。--check 退出 1 代表尚有缺口，2 表示输入或执行错误，0 只说明登记项满足结构条件。它不验证语义真实性、文档是否真的被读懂、检查项是否穷尽或上游材料是否可信。授权、实际核验和进化晋升各自独立。
