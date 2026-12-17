---
name: task-strategy
triggers: Explore 后需要选择 ESSENCE 路径、Wiki 检索视图或验证强度；需要确定主/辅场景与置信度；新事实要求重路由；简单事实任务需要快速路径；有校准样本需要收紧 ESSENCE 深度
---
# task-strategy · 任务策略编译器

## 输入
Explore 的现象、目标、约束与已知证据；可选的主/辅场景、置信度和理由（显式给出时按 provided 记录）。可选：校准样本 `cases.jsonl`（由 `scripts/et_log.py` 产出）。

## 输出
符合 `references/task-routing.md` 的暂定策略契约；重路由时追加 revision/history。使用 `--out` 时写入指定 JSON 且 stdout 只给一行以 `[OK]` 开头的 ASCII 摘要，否则输出完整契约到 stdout。契约额外写入来源字段（见下）。exit 0 = 契约成立；exit 2 = 证据或参数不足（未知场景、坏 JSON、缺 budget、超预算、无法计算置信度）；exit 1 = 写入失败。

## 预算
只加载命中场景的 JSON；每个场景 <500 tok，脚本会实测并在超限时 exit 2。场景评分在脚本内部读取全部场景 JSON，但只有命中场景的内容进入上下文，脚本自身的内存不进入上下文。契约本身默认预算 1500 tok（`--budget-tokens` 可调），实测算入 `estimated_tokens`；超预算时按下述顺序裁剪，仍超则 exit 2。

token 估算（`estimate_tokens`）：中文按 2 字符 1 tok，拉丁按词计 1.3 tok，其余符号 4 字符 1 tok。裁剪顺序固定为 `retrieval.strategy` → `verification.required_evidence` → `wiki_view.drill_down_when`，每类从尾部删且至少保留 1 项；被裁剪项数量记入 `budget.trimmed_count`，明细打到 stderr。

## 与本体关系
实现本体的任务策略契约接口；本体没有它仍能按 ESSENCE 默认流程运行。它不替代 Wiki，也不选择具体 Skill。低置信度降级、场景选择与校准都是可撤销假设，不是任务永久标签。

## 场景选择与置信度（计算优先）

`--scene` 缺省时，脚本对任务文本与全部场景打分并自动选最高分；`--confidence` 缺省时由同一分数分布推导。两者都在契约 `scene.scene_source` / `scene.confidence_source` 里记录 `computed` 还是 `provided`，调用方自报时不会被伪装成计算结果。

评分字段（策略 JSON 可选字段，全部为字符串数组；中文字符串按子串匹配，拉丁串按词集合匹配）：

| 字段 | 权重 | 含义 |
|---|---|---|
| `keywords` | +1.0 | 该场景的典型任务词 |
| `signals` | +0.6 | 较弱但存在的提示词 |
| `anti_signals` | -1.0 | 出现即说明不该用该场景 |

`score_scenes(task)` 返回按分数降序、同分按场景名升序的排列表，每项含 `scene` / `score` / `raw` / `matched`。分数 = clamp(raw / 3.0, 0, 1)，即 3 个关键词命中即满分；`raw` 保留未归一化的权重和，可被反信号拉到负数（此时 score 记 0）。

词表按真实语句调过并固化为回归用例（见「测试」）：故障的自然说法（发不出去 / 连不上 / 打不开 / 白屏 / 超时 / 卡住）、拼装语汇（拼成 / 闭环 / pipeline）、查询语汇（在哪 / 怎么看 / 有没有 / 地址）、学习语汇（想学 / 搞懂 / 怎么用 / 零基础）都在 keywords 里；`理解` / `原理` 这类跨场景词只放 signals（0.6），避免抢走 analysis。learning 的 anti_signals 专门挡住 报错/排查/定位/复盘/故障，防止单字"学"式误伤。

已知边界：匹配器只切拉丁词与中文二元组，纯数字错误码（`401`、`500`）本身不进词表，裸错误码不会命中任何场景；要靠同一句里的中文症状词（`发不出去`、`白屏`、`状态码`）落场景。要支持裸错误码必须改匹配逻辑，本次按"只改数据层"约束不做。

置信度规则（`top` = 主场景分数，`second` = 其他场景最高分，`margin = top - second`）：

- `high`：`top >= 0.60` 且 `margin >= 0.15`
- `medium`：`top >= 0.30`
- `low`：其余情况，进入澄清降级（Explore→Strip、Wiki L0、轻量检索、`clarification-first` 验证档）

失败即显式：任务文本没有命中任何关键词（top = 0）时不再静默产出 low 契约，而是 exit 2 并提示传 `--scene` 或 `--confidence`。显式传 `--scene` 但文本无该场景命中时同样 exit 2，要求补 `--confidence` 或改场景。

## 校准（可选）

`--calibrate --cases <cases.jsonl>` 用真实案例选**最小充分 ESSENCE 深度**：

- 输入 schema（每行一条 JSON，来自 `scripts/et_log.py`）：`schema_version`、`outcome`、`stages`，以及 `scene`（显式场景名）或 `route_id`/`task`（回落到当前主场景）。缺 `stages` 的记录只计入场景总成功率，不参与深度分析；`unverified`/`abandoned` 不计入样本。
- 每场景统计 n、成功数、成功率与 Wilson 95% 下界（`wilson_lower`，小样本下保守）。
- 候选路径 = 声明路径的、仍含 Explore 与 Consolidate 的前缀；对每个候选取"阶段覆盖该前缀"的案例子集，从最短候选开始，取第一个 n >= `--calibrate-min-samples`（默认 3）且下界 >= `--calibrate-target`（默认 0.60）的路径；无达标者回落声明路径。
- 结果写入契约 `calibration`：样本来源、`cases_sha256`、目标、最少样本数，以及每场景的 n/成功率/下界/各候选深度的曲线。

## 契约来源与严格校验

契约必带：`schema_version`(2)、`strategy_version`（技能 VERSION）、`strategies_sha256`（本次用到场景的策略文件 sha256）、`generated_by`、`estimated_tokens`、`scene_selection`（评分依据与阈值）；用了校准则加 `calibration`。`validate_contract` 拒绝未知顶层字段、要求 `budget`（含 `profile`/`max_tokens`），生成时强制来源字段齐全；旧契约（无来源字段）仍可读入并重路由，重写时补齐来源。

## 场景清单

| 场景 | 用途 |
|---|---|
| `general` | 未形成明确场景时的完整默认闭环 |
| `analysis` | 理解对象、拆解现象并建立分层本质 |
| `research` | 获取外部事实、比较来源并形成可引用认识 |
| `retrospective` | 复盘任务并区分事实、事后解释和新假设 |
| `assembly` | 把已有组件或工作流拼装成逻辑闭环 |
| `design` | 架构或方案设计、技术选型与闭环拼装 |
| `fact` | 简单事实查询的最小闭环，不启动重型推理 |
| `learning` | 按前置概念和共性组织可迁移学习 |
| `diagnosis` | 沿故障关系和证据 DAG 排查并修正假设 |
| `algorithm` | 把任务形式化为状态空间/动态规划/贪心/搜索/图论问题：第一层本质=问题的抽象结构，叠加=结构逐层精化，验证=攻击边界条件与反例（小规模穷举、构造反例、检查不变量），验证档 `counterexample-attack`；路径 Explore→Strip→Stack→Extract→Network→Consolidate，与 `references/algorithm-thinking.md` 一致 |

## 用法
```bash
# 查看可选场景
python scripts/strategy.py --list

# 计算式编译：场景与置信度都由任务文本推导
python scripts/strategy.py --task "服务启动后偶发报错，日志里有堆栈" --out route.json

# 显式指定；--secondary 会去重并排除主场景
python scripts/strategy.py --task "设计 X" --scene design \
  --secondary research --confidence high --rationale "调研后选型" --out route.json

# 重路由；保留历史。--secondary 为空时继承旧契约的附属场景，--clear-secondary 显式清空
python scripts/strategy.py --contract route.json --scene diagnosis \
  --confidence high --reason "新证据推翻初始场景" --out route.json

# 用样本校准深度并收紧预算
python scripts/strategy.py --task "服务启动后偶发报错" --calibrate \
  --cases .essence/cases.jsonl --calibrate-target 0.6 --budget-tokens 900 --out route.json
```

## 测试
```bash
python -m unittest discover -s plugins/task-strategy/tests -v
```

测试里固化了 8 条真实任务语句（诊断/拼装/查询/学习/分析/设计/复盘/算法各一），用子进程跑真实 CLI，断言 exit 0、主场景等于期望值、来源为 computed、且不落进低置信度澄清降级；改词表前后都必须全绿。

场景定义在 `strategies/<name>.json`，是文档与脚本的同一事实源。新增场景只增加 JSON（含 `keywords`/`signals`/`anti_signals`），不改脚本；修改契约结构仍需改本体协议。