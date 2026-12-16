---
name: evolution-gate
triggers: 新模式或本体补丁准备复用／晋升；需要回放假阳性、反例或生产结果；需要把回归写入 Wiki；需要验证用户委托自治范围
---
# evolution-gate · 证据、Wiki 回归与晋升门禁

## 职责

区分“看起来成功”与“经独立结果核验成功”。校验案例、独立 context、负例、反例解决、真实使用结果、回归和回滚目标。脚本只做确定性检查，不做语义裁决，不自动修改本体。

## 输入

- `.essence/cases.jsonl`：由 `wiki/cases/*.md` 派生的案例索引。
- 提案 JSON：类型、状态、目标、范围、支持／负例／反例、预期效果、护栏和回滚版本。
- 回归 JSON 或 `.essence/wiki/regressions/*.md`：基线、候选、`tier`、本次选择、实际通过／失败案例及护栏指标。
- 可选委托策略 JSON：用户、期限、类型、目标和允许的转换；引擎不得自行签发。

## 晋升与自治

```text
hypothesis → candidate → shadow → canary → active
                            │        │
                            │        └ 用户批准或有效委托
                            └ 可自动进行无生产影响的影子实验
```

- 行为类至少两个不同 context 的验证成功案例、一个实际负例和至少一个真实使用成功观察。
- 历史反例必须关联新的验证成功案例并通过回归，不能靠文字解释消除。
- 进入 canary/active 需用户明确批准或有效事前委托，且回归 `tier` 必须为 `full`；smoke／related 只用于 shadow 实验筛选。
- 新回归报告必须记录 `selected_case_ids`，并等于实际通过／失败案例的并集；`not-run` 计划不能写成通过报告。
- `protocol` 的生产晋升只能逐次人工批准。
- 门禁通过只表示有资格进入下一状态，不证明为真理。委托只授权证据判定与限定执行，不授权扩大自身权限。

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

行为回归的 baseline 和 candidate 应为不同的非空版本标识。支持和负例使用独立案例 ID，各列表不得重复，context 去除首尾空白后计数。这里无法证明实际来源独立，也不证明候选质量更高，仍需核对留出案例与结果。

进入 canary/active 的行为提案需有一对场景和 source_family 均不同的支持案例，并有至少一个不同底稿的负例。et_log.py --source-family 或 shadow 任务 source_family 标记原始任务族。旧记录可回放，缺来源不能替代独立证据。不同标签不证明独立性，需核对来源与未披露反例。
