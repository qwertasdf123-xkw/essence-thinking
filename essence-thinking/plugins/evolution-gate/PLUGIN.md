---
name: evolution-gate
triggers: 新模式或本体补丁准备复用／晋升；需要回放假阳性、反例或生产结果；需要把回归写入 Wiki；需要验证用户委托自治范围
---
# evolution-gate · 证据、Wiki 回归与晋升门禁

## 职责

区分“看起来成功”与“经独立结果核验成功”。校验案例、独立来源、负例、反例解决、真实使用结果、回归和回滚目标。门禁是**统计口径**：支持案例数量 + Wilson 置信下界 + 独立来源分组 + 反例解决率 + 护栏指标，而不是“凑够两个案例”。脚本只做确定性检查，不做语义裁决，不自动修改本体。

## 输入

- `.essence/cases.jsonl`：由 `wiki/cases/*.md` 派生的案例索引。
- 提案 JSON：类型、状态、目标、范围、支持／负例／反例、预期效果、护栏和回滚版本。
- 回归 JSON 或 `.essence/wiki/regressions/*.md`：基线、候选、`tier`、本次选择、实际通过／失败案例、护栏指标；可选的 `gate_policy` 与基线逐案例结果。
- 可选委托策略 JSON：用户、期限、类型、目标和允许的转换；引擎不得自行签发。其 `gate` 字段可覆盖门禁阈值。

## 输出

- `evaluate`：stdout 一份 JSON 评估结果（字段见“输出字段”）。退出码 `0` 具备资格；`2` 证据或授权不足；`1` 数据格式错误。
- `record-regression`：`.essence/wiki/regressions/<suite>.md` 双通读报告（人读正文 + 唯一 JSON 契约块），并刷新 `wiki/moc/moc-evolution.md` 索引。**同名报告已存在时写入带时间戳后缀的新文件，永不覆盖历史。**
- `validate-case`：案例库校验结果（`{"valid": true, "cases": n}`）。

## 预算

- 加载：本文件正文 < 10 KB（≈3k token），只在路由命中时读入；`scripts/gate.py` 不读入上下文，直接执行。
- 运行：纯 stdlib，无第三方依赖；单次 `evaluate` 为毫秒级，案例库与回归报告各读一次。
- 输出：`evaluate` 的 JSON 约 2–4 KB（含 `evidence_score.components` 与 `gate_policy`）。

## 与本体关系

依赖 SKILL.md 的“结果证据 ≠ 流程 PASS”与晋升生命周期；具体阈值与检查方式属于插件的软约束，本体没有本插件仍然完整（人工按同一口径判断）。插件只把软约束变成确定性检查，不改本体、不签发授权。

```text
hypothesis → candidate → shadow → canary → active
                            │        │
                            │        └ 用户批准或有效委托
                            └ 可自动进行无生产影响的影子实验
```

## 门禁策略 gate_policy

解析优先级：**回归报告 `gate_policy` > 委托策略 `gate` > 默认值**；未知字段忽略。

| 字段 | 默认 | 含义 |
|---|---|---|
| `min_support_n` | 3 | 支持案例数量下限 |
| `p_min` | 0.30 | 验证成功率的 Wilson 下界下限 |
| `min_contexts` | 2 | 独立来源组下限（context 数与任务来源组数取小） |
| `min_negative_cases` | 1 | 负例数量下限（仅行为类） |
| `require_production_success` | true | 是否要求至少一个生产 success（仅行为类） |
| `min_resolution_rate` | 1.0 | 反例解决率下限 |
| `z` | 1.96 | Wilson 下界使用的分位数 |
| `alpha` | 0.05 | 配对 McNemar 检验的显著性水平 |
| `allow_net_improvement` | false | 是否按配对检验容忍失败案例 |
| `min_score` | null | 证据评分下限；null 表示不强制 |
| `guardrails` | [] | 护栏规则列表，见下 |

护栏规则形如 `{"metric": "false_positive", "op": "<=", "value": 0.05}`，`op` 取 `>=`、`<=`、`==`、`!=`、`in`（`in` 的 `value` 为列表）。声明了就必须逐条通过；未声明时只要求 `metrics` 存在且非空。

## 规则（统计口径）

1. 支持案例数量 >= `min_support_n`。
2. 支持案例“验证成功率”的 **Wilson 下界** >= `p_min`。验证口径按类型区分：行为类必须是 `validated-success`；非行为类可接受 `validated-success` 或 `unverified`，但必须有非空 `independent_evidence`。
3. 独立来源：`min(不同 context 数, 不同任务来源组数)` >= `min_contexts`。来源组由案例的任务文本派生（`task`/`task_text` → `expected_result` → `observed_result` → `context`，小写、去日期、去数字、去标点、去停用词后取摘要）；只统计通过验证口径的支持案例。同一任务的重复运行会折叠成一组，不再算作交叉验证。
4. 负例 >= `min_negative_cases`，每个负例必须 `validated-success`、有非空 `negative_checks` 且进入通过的回归集（仅行为类）。
5. 至少一个支持案例 `production_result == "success"`（仅行为类；`require_production_success=false` 可关闭）。
6. 反例解决率 `resolved/total` >= `min_resolution_rate`，理由里带具体数字（如 `反例解决率 2/3 = 0.67 < 1.00`）。
7. 进入 canary/active 必须 `tier == "full"`，且需要用户明确批准或有效事前委托；`protocol` 只能逐次人工批准。
8. 护栏指标满足 `guardrails` 的每条声明（未声明时 `metrics` 必须非空）。
9. 失败案例默认一票否决；`allow_net_improvement=true` 时按配对检验容忍（见下）。

## 非行为类修订（nonbehavioral）

旧版本在此提前返回，跳过了支持案例、独立来源、full 回归与授权检查——这是一个真实绕过。现在 `nonbehavioral` 与行为类走**同一套**证据与授权规则，只豁免两项：**负例要求**与**生产 success 要求**。目标状态固定为 `active`（不经 shadow 阶段），因此 `tier` 必须是 `full`，且必须有用户批准或有效委托；输出同样包含 `evidence_summary`、`approval_source`、`experiment_allowed`、`human_approval_required`。

## 配对比较（净改进）

回归报告提供基线逐案例结果时计算：
`b = |基线失败且候选通过|`，`c = |基线通过但候选失败|`，`p = P(X <= c)`，其中 `X ~ Binomial(b+c, 0.5)`（单侧精确 McNemar）。

- 默认 `allow_net_improvement=false`：任何失败案例都阻塞（旧行为）。
- 开启后：仅当 `c <= b` 且 `p <= alpha` 才容忍失败案例，否则给出“净改进统计检验未通过”。
- 基线结果可用 `baseline_passed_case_ids` / `baseline_failed_case_ids` 列表，或 `baseline_outcomes` 映射（`{case_id: "pass" | "fail"}`，覆盖同名列表项）。未提供时输出 `paired_test.skipped_reason`，并在 `notes` 显式说明检验已跳过。

## 证据评分

`evidence_score` 输出 0..100 分与 `components`（每项含 `value`/`weight`/`detail`）：样本充分度 20、统计置信 25、来源多样性 15、反例覆盖 15、回归层级 10、证据完整性 10、授权 5。`min_score` 非空且评分更低时阻塞。

## 输出字段

保留原有键：`eligible`、`proposal_id`、`current_state`、`recommended_state`、`auto_apply_allowed`、`experiment_allowed`、`approval_source`、`human_approval_required`、`reasons`、`evidence_summary`、`note`。

新增：`notes`（豁免与跳过的说明）；`evidence_summary` 新键（`verified_support_cases`、`verified_rate`、`wilson_lower_bound`、`independent_origins`、`effective_contexts`、`resolved_counterexamples`、`counterexample_resolution_rate`、`paired_baseline_available`、`paired_b`、`paired_c`、`paired_p_value`、`kind`、`target`）；`gate_policy`；`gate_policy_sources`；`evidence_score`；`paired_test`。

`approval_source` 取值：`explicit-user`（本次人工批准）、`delegated-policy`（有效事前委托）、`not-required`（未取到批准或无需批准）。`human_approval_required` 表示“进入 canary/active 需要人工决策且未被委托覆盖”。

## Windows 与健壮性

- 文件名过滤 Windows 保留设备名（`CON`、`PRN`、`AUX`、`NUL`、`COM1..9`、`LPT1..9` 及其结尾形式），保留名加 `suite-` 前缀，避免写 `CON.md` 时的 `OSError`。
- 回归报告同名时追加时间戳后缀（`<suite>-YYYYmmdd-HHMMSS.md`），保留原始失败、不覆盖历史。
- `tier` 缺省为 `legacy` 时不再静默跳过 `selected_case_ids` 一致性：只要报告里有通过／失败案例就要求等于其并集（否则给理由）；确有豁免则在 `notes` 显式说明。
- 未预期异常统一转成 `{"eligible": false, "error": ...}` 并以退出码 1 结束，不抛裸 traceback。
- stdout 非 tty 时强制 UTF-8 输出，tty 时保留码页并降级不可编码字符（GBK 控制台安全）。

## 用法

```bash
python scripts/gate.py validate-case --cases .essence/cases.jsonl

# 把回归写成 Wiki 中的人机双通读报告
python scripts/gate.py record-regression --workspace <项目> --regression regression.json

# 直接读取 Wiki 回归报告
python scripts/gate.py evaluate \
  --proposal proposal.json --cases .essence/cases.jsonl \
  --regression .essence/wiki/regressions/<suite>.md

# 用户本次明确批准
python scripts/gate.py evaluate ... --human-approved

# 或读取用户事前授权策略
python scripts/gate.py evaluate ... --policy autonomy-policy.json
```

退出码：`0` 具备资格；`2` 证据或授权不足；`1` 数据格式错误。保留原始失败，不覆盖历史。

测试：`python -m unittest discover -s plugins/evolution-gate/tests -v`（24 项，含 nonbehavioral 绕过回归）。
