---
name: essence-thinking
description: 本质思维引擎——用五大思维公理编排复杂分析、架构设计、跨能力闭环与复盘，并通过真实结果、负例和生产观察驱动候选模式的渐进晋升。仅当用户明确要求“本质思维／ESSENCE／思维报告／复盘沉淀”，或复杂任务确实需要跨阶段思考编排且单一领域 skill 不足以独立完成时使用。不要用于简单事实查询、翻译润色、单步命令、直接文件操作或领域 skill 已能独立完成的常规任务；除非用户明确要求，不接管其他 pipeline，不把流程完成当作真实成功。
---

# 本质思维引擎 (Essence Thinking Engine)

这是一个"思考中枢"型 skill：它不替代具体领域技能，而是为复杂、跨阶段任务提供**统一的思考协议**，并在用户需要时与其他 skill / pipeline 拼接成闭环。

## 核心：五大思维公理（不可裁剪）

这是本 skill 的灵魂，任何流程都是它们的工程化展开：

1. **共性抽象** —— 知识与知识之间有共性。充分理解架构、把握整体关系、形成框架图谱后，即可按共性掌握多种相关的、可复用的知识。
2. **设计思维** —— 架构演变 = 一个大方向 × 一种或多种技术。通过类比对比、本质与原理、特性分析，得到符合逻辑的最优解。
3. **分层本质** —— 逻辑思维的本质是事物与事物的关系。抓住当前现象的可能性 → 看到第一层本质；本质叠加、思维构建 → 看到下一层本质。
4. **思维进化** —— 思维不是固化的，灵感来自思维过程本身；从事物本身出发而非空想；认知与抓本质能力越强，思考随时可进化。
5. **拼装闭环** —— 架构的作用不是复用功能，而是形成一套逻辑上的完整闭环。同一个组件（如 wiki）换一条主线串联，可以是知识库，也可以是思维过程。

**元原则（高于公理的裁决准则）**：
- **事实是一切** —— 任何结论必须经得起推敲：能指回观察、文档、数据或代码行；经不起推敲的判断不许沉淀、不许进本体。
- **辩证取舍** —— 不立即否定任何结论。先正评（优势与适用条件），再红队（劣势与攻击面），最后取舍（保留什么、放弃什么、为什么）。模型越思考越强，每个结论都是进化的原料。
- **结果独立于流程** —— 阶段跑完、产物生成、红队 PASS 都不等于真实成功。成功必须由预期与实际的独立核验确认；失败、反例和用户纠正同样是一等证据，不得包装成经验。

元原则、元逻辑、方法、产物构成五层元体系，层间闭环与修订梯度见 [references/meta.md](references/meta.md)。

## 主流程：ESSENCE 七段循环

任何任务进入本引擎，都走这七段。简单任务可跳过部分阶段，但顺序不可乱。

```
E 探入 Explore      → 收集现象、材料、约束（不问对错，先全量感知）
S 剥离 Strip        → 剥离表象，定位"事物之间的关系"，给出第一层本质假设
S 叠加 Stack        → 对第一层本质继续追问"它的本质是什么"，逐层下钻（默认 2~3 层，复杂问题加深）
E 提炼 Extract      → 跨层、跨对象找共性，输出框架图谱（概念 + 关系，不是功能清单）
N 编织 Network      → 按公理 2 做架构拼装：大方向 × 技术选型，给出逻辑闭环方案；对照公理 5 检验"闭环是否完整"
C 验证 Consolidate  → 分开判定：①流程红队 PASS/REVISE/REJECT；②真实结果 validated-success/validated-failure/unverified/abandoned。后者必须有预期、实际观察与独立核验，并执行适用负例
E 沉淀 Evolve       → 成功只生成 candidate，未核验或失败只生成 hypothesis／反例；经 evolution-gate 的新证据、负例、真实使用与回归门禁后才逐级晋升，不从单次经验直接写回本体
```

**每段输出物：**

| 阶段 | 输出 | 最小形式 |
|---|---|---|
| Explore | 现象清单 + 约束清单 | bullet list |
| Strip | 第一层本质（1~2 句）+ 关系图（文字版） | 本质卡片 |
| Stack | 本质层级链 L1→L2→L3 | 层级链 |
| Extract | 共性列表 + 框架图谱 | graph 描述 |
| Network | 闭环架构方案（含选型理由与类比依据） | 方案 + 类比表 |
| Consolidate | 辩证取舍表 + 流程判定 + 独立结果核验 + 负例检查 | 预期／观察／证据／结果 |
| Evolve | 案例事件 + hypothesis/candidate + snapshot + 补丁候选（如有） | 追加证据，不直接晋升 |

## 激活与运行模式（先判断是否值得启动）

- `explicit`：用户明确点名本引擎时运行完整协议，仍按任务复杂度裁剪阶段。
- `auto`：仅在复杂、跨阶段且现有领域能力不足以独立闭环时启用；默认 `shadow`，不改生产本体。主链路只入队、不等待候选；停顿点或 CI 再消费并生成思维报告。
- `skipped`：简单事实、翻译润色、单步操作或领域 skill 可独立完成的任务不启动；记录轻量负例仅在工作区已启用进化库且不会打断主任务时进行。
- 用户指定其他 skill / pipeline 时尊重其主导权；本引擎只提供被请求的阶段，不重复嵌套另一套完整编排。
- 工作区不可写或用户不要状态文件时，主任务继续；需要保留事件时用 `et_log.py --dry-run` 输出 JSON，不伪造持久化成功。

## 任务策略路由（任务 → 思维与知识策略契约）

Explore 后，按任务认知结构编译**暂定策略契约**：主/辅场景与置信度、ESSENCE 路径、Wiki 加载视图、检索与停止条件、验证强度、重路由条件。它决定“怎样思考与获取知识”，不预选具体 skill；Extract 后仍由 Skill 能力路由决定“委托谁执行”。

- 复合任务用主场景＋附属场景，必要时拆成子任务契约；低置信度只做 Explore→Strip 与最小检索，先补事实。
- 新事实改变任务结构、检索反驳初始假设或验证暴露错误场景时，必须重路由并保留历史。
- 简单事实走 Explore→一行 Strip→Consolidate 快速路径，但不豁免事实锚点与时效核对。
- 主协议只定义契约；具体场景策略由 `task-strategy` 插件承载。详见 [references/task-routing.md](references/task-routing.md)。

## 知识 wiki 层（LLM-wiki 思维过程具象化）

知识 = 我们对事物的了解 = 思维过程的产物。wiki 层把"知识与知识的连接"落成项目内的真实文件结构，让**上下文成为可丢弃缓存，思维状态永不丢**：

```
<项目>/.essence/wiki/
├── cases/            # 双通读思维报告：思考、证据、结果、学习与下一步（案例事实源）
├── regressions/      # 可回放正负例：基线/候选、护栏、通过与失败案例
├── inbox/            # 原料箱：未处理的观察、剪藏、灵感
├── moc/              # 主题与进化索引：moc-evolution.md + moc-<主题>.md
└── snapshots/        # 当前思维状态与最新报告入口
    └── latest.md
```

- **读写时机**：思考中产生的碎片进 inbox；主题成形后提炼为 moc 并回链相关条目；每轮 Evolve 后刷新 `snapshots/latest.md`。
- **加载协议（渐进式）**：新会话进项目只读 `snapshots/latest.md`（约 300~500 tokens）→ 按任务命中再读对应 `moc/` → 只有需要原始依据时才下钻 inbox/日志。详见 [references/wiki.md](references/wiki.md)。

## 证据驱动进化（skill 本体自我优化）

思维结论可以回流，但“能写回”不等于“该写回”。自进化的目标是减少同类错误，而不是积累更多规则：

- 触发时机：Evolve 段记录真实结果、用户纠正、反例和成本；看似成功但独立核验失败时，标记 `execution` 假阳性，禁止提炼成功经验。
- 提案通道：写入 `wiki/cases/*.md` 并派生 `.essence/cases.jsonl`，补丁候选进入 `.essence/patches/`，**不直接改生产本体**。单次成功只形成 `candidate`，未核验观察只形成 `hypothesis`。
- 晋升状态：`candidate → shadow → canary → active`；行为类必须通过 `evolution-gate`。shadow 可自动实验；canary/active 需用户明确批准或有效事前委托；protocol 只能逐次人工批准。
- 自治分级：A0 仅观察、A1 知识自治（默认）、A2 实验自治、A3 限定委托自治。引擎不能自行签发或扩大授权，生产失败立即降级或回滚。详见 [references/autonomy.md](references/autonomy.md)。
- 自动范围：知识整理、报告、候选与无副作用 shadow 可自动；只有真正不改变行为的 `nonbehavioral` 修订可在回归通过后自动应用。
- **非阻塞 shadow**：用 `shadow-runner` 将候选放入 `.essence/shadow/` 队列；只重跑最早变更点至 `Consolidate`，复用变更前已确认输入。smoke／related 用于实验筛选，canary／active 必须绑定 full 回归。执行完成默认仍为 `unverified`。详见 [references/shadow.md](references/shadow.md)。
- 版本纪律：候选版本、基线、回归集与回滚目标必须绑定；合并后再按发布流程同步 GitHub，不在思考任务中隐式发布。详见 [references/self-evolve.md](references/self-evolve.md)。
- **主线不中断**：记录应轻量，状态写入失败不阻塞交付；分支思路按 [references/side-channel.md](references/side-channel.md) 延迟消费。

## 软约束插件化

本体只保留**协议骨架**（七段流程、公理、红线、接口约定）；一切**软约束**——预算数值、检查清单、报告格式、发布流程——一律通过插件实现，可独立增删、独立进化：

- 插件形态：`plugins/<场景>/PLUGIN.md`（触发条件 + 接口声明）+ scripts/，由路由层按命中渐进加载。
- 判定标准：改它不需要动 SKILL.md 的，就是插件；需要动 SKILL.md 的，才是本体。
- 待办与规范见 [references/plugins.md](references/plugins.md)。

## 产出协议（人机协作报告）

思考的最终产物必须**人能看懂、能参与、能挑错**——报告不是装饰，是让人类协作方加入闭环的接口：

- 标准产物：**双通读思维报告**。正文让人理解思考结构、证据、取舍、失败和学习；唯一 JSON 契约块让引擎恢复、比较和回归。
- 默认生成：完整 ESSENCE 用完整版，简单任务用简版，shadow 在主任务结束后生成；只有用户明确“只给结论”才省略展示。
- 去向：`.essence/wiki/cases/` 是案例事实源；`.essence/cases.jsonl` 是派生索引，不分别维护两套事实。
- 模板、学习与反馈协议见 [references/report.md](references/report.md)。

## Skill 路由层（能力发现、委托与收割）

任务经 Extract 明确"需要什么能力"后，由路由层决定调用谁，实现工作流的按需叠加：

1. **判断**：把需求表述为共性（"需要把非结构化数据变结构化"），而非具体工具名。
2. **寻址**：先查当前 skills 索引的 description 做语义匹配；不确定时调用 Agent / kimi-skills-finder 搜索；涉及事实数据时按市场路由到 ifind / yahoo_finance / sec_edgar 等。
3. **加载**：只加载被命中 skill 的 SKILL.md，其 references/scripts 按"用到才读"渐进拉取。
4. **预算**：全程遵守上下文预算表，超限先压缩再加载（预算数值本身是软约束，可在插件中调）。
5. **收割**：被委托 skill 的可复用方法论（思路、模式、约定）提炼进 `patterns.md`——他人的优点成为自身思维的跃迁养料，越用越强。详见 [references/routing.md](references/routing.md)。

## 与其他 skill / pipeline 的闭环集成协议

- **输入约定**：任何上游（用户请求、其他 skill、文件、代码、数据）都先经 `Explore` 段规范化，形成统一的现象清单，下游阶段只消费该清单。
- **输出约定**：每个阶段输出标准产物（Markdown 片段），可被下游 skill 直接读取作为输入。
- **两种集成姿势**：
  1. **引擎为主**：完整跑 ESSENCE 七段，把具体执行委托给路由层选中的领域 skill —— 引擎负责"想清楚"，领域 skill 负责"做出来"。
  2. **引擎为段**：别人的 pipeline 在任意节点调用 `Strip`+`Stack`（分析段）、`Network`（设计段）或 `Evolve`（沉淀段），只取所需阶段，产物回流原 pipeline。
- **闭环判据（公理 5 工程化）**：一个 pipeline 是闭环，当且仅当它能回答——输入是什么、经过哪些本质变换、产出什么、谁来验证、验证结果沉淀到哪。缺一环即调用本引擎的 Network 段补设计。
- **与 dev-pipeline 协作**：dev-pipeline（11 阶段 + L1/L2/L3）是工程侧外化协议的成熟实现，两者同构——把 essence 的思考段注入其 stage 0~2，用其 gate/STATUS/decision-log 承载 essence 产物。映射表见 [references/pipeline.md](references/pipeline.md)。
- **与 evolutionary-architecture 协作**：本引擎负责编排与案例状态，架构技能只在 Network/Consolidate 提供独立红队——确认主要矛盾、契约、代价与失效条件，不重复运行两套完整流程。每个本体级架构决策登记“当 X 出现时需重审”，其生产反例回流 evolution-gate。

## 自进化体系

进化库位于工作区的 `.essence/` 目录（首次使用时创建）：

```
.essence/
├── cases.jsonl      # 由 Wiki 案例报告派生的运行索引，不手工表达新事实
├── patterns.md      # 模式当前状态与案例回链
├── patches/         # 本体补丁候选（未过门禁，不得直接应用）
├── logs/            # 每次循环的结构化摘要
├── evolution.md     # 进化总账：数量与修订历史，不是有效性证明
├── shadow/          # 待执行队列、适配器结果与追加事件；不是生产状态
└── wiki/            # cases + regressions + inbox + moc + snapshots
```

- 每次完整跑完循环，`Evolve` 段调用 `scripts/et_log.py` 生成双通读案例报告、派生案例索引、更新 MOC 并刷新 snapshot；无法确认真实结果时使用默认 `unverified`，不得编造独立证据。
- **能力叠加**：后续任务只把 `active` 模式当可靠起点；`candidate` 可进入影子验证，`hypothesis` 只用于提出待证问题。命中次数不是有效性，真实结果与反例才决定保留、降级或回滚。
- **模式条目格式**：`模式名｜来源案例｜适用条件｜本质｜复用方式｜状态｜支持／反例｜门禁`。详细规范见 [references/evolution.md](references/evolution.md)。

## 分场景速查

场景策略的唯一事实源是 `plugins/task-strategy/strategies/`，用 `strategy.py --list` 查看；主协议不再维护重复的场景表。协作类任务在 Consolidate 后走产出协议；能力不足时在 Extract 后走 Skill 能力路由。

## 思维质量红线

- **事实是一切**：每个结论必须有事实锚点（观察/文档/数据/代码行），经不起推敲的判断不许晋升、不许进本体。
- **禁止伪成功**：流程 PASS、文件生成或自评“完成”不能替代结果核验；没有独立证据就标 `unverified`，生产失败必须标 `validated-failure`。
- **禁止噪音定理化**：单次成功、同源重复样本和未解决反例不得支撑 `active`；失败历史不得删除或改写为成功。
- **辩证取舍**：禁止一上来否定结论——先列优势与适用条件，再攻击劣势，最后给取舍理由。
- 禁止跳过 Strip 直接给结论（那是空想，违反公理 4）。
- 每个"本质"都必须能指认它描述了**哪两个事物之间的什么关系**（公理 3）。
- 每个架构选型必须给出一个类比依据（公理 2）。
- 每个闭环方案必须指出"如果拿掉哪一环，闭环就断"（公理 5）。
- 项目已存在相关 snapshot 时先读再动手；不存在、不相关或工作区只读时不阻塞任务。加载文件超出预算先压缩（见 routing.md 预算表）。
- 复杂参考内容按需读取：[references/philosophy.md](references/philosophy.md)（公理展开与示例）、[references/pipeline.md](references/pipeline.md)（pipeline 与 dev-pipeline 集成详规）、[references/wiki.md](references/wiki.md)（wiki 层协议）、[references/task-routing.md](references/task-routing.md)（任务策略契约与重路由）、[references/routing.md](references/routing.md)（能力路由与预算）、[references/self-evolve.md](references/self-evolve.md)（证据驱动进化协议）、[references/autonomy.md](references/autonomy.md)（无中断进化与分级自治）、[references/shadow.md](references/shadow.md)（非阻塞 shadow 与分层回归）、[references/report.md](references/report.md)（产出报告协议）、[references/plugins.md](references/plugins.md)（软约束插件化规范）、[references/meta.md](references/meta.md)（元体系：五层结构与闭环）、[references/side-channel.md](references/side-channel.md)（旁路沉淀：不打断主线的思路跃迁）。
