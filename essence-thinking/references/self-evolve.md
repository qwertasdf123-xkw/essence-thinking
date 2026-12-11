# 证据驱动进化协议（skill 本体自我优化）

当 Evolve 段沉淀模式、发现伪成功、评审补丁或准备晋升时读取。核心不是“不犯错”，而是让错误改变下一次流程，同时防止噪音被写成定理。

## 目录

1. 两类成功与两类证据
2. 案例事件
3. 晋升生命周期
4. 反例、过拟合与回滚
5. 自动应用边界
6. 版本与发布

## 1. 两类成功与两类证据

**流程判定**回答“思考与红队是否按协议执行”：`PASS / REVISE / REJECT`。

**结果判定**回答“真实任务是否达到预期”：

| 结果 | 含义 | 能形成什么 |
|---|---|---|
| `validated-success` | 预期、实际观察与独立核验一致 | 一个 candidate 支持案例 |
| `validated-failure` | 独立证据证明未达到预期 | 反例、失败假设、流程修正候选 |
| `unverified` | 只有流程结果或观察不足 | hypothesis；不得作为成功经验 |
| `abandoned` | 任务中止、误触发或用户绕过 | 激活／路由负例，不证明领域结论 |

独立核验可来自自动化测试、工具实际结果、用户验收、外部事实源或生产观察。模型再次自评、报告写得完整、文件成功生成，都不能单独充当独立核验。

## 2. 案例事件

`et_log.py` 生成 `wiki/cases/*.md` 双通读思维报告、人类日志，并派生 `.essence/cases.jsonl` 索引。报告正文与唯一 JSON 契约共同保存思考、结果和学习。最小结果证据包括：

```yaml
case_id: case-...
context: 独立任务或场景标识
mode: baseline | shadow | canary | production
process_verdict: PASS
outcome: validated-success
expected_result: 可观察的预期
observed_result: 实际观察
independent_evidence: [测试、用户验收或生产证据]
negative_checks: [实际执行过的负例]
production_result: success | failure | not-observed
false_positive_type: none | activation | execution | pattern | route | promotion
```

`PASS + unverified` 是合法状态；`PASS + validated-success + 无独立证据` 不是合法状态。看似成功但实际失败应记为 `validated-failure + execution`，不得再生成成功模式。

工作区不可写时用 `--dry-run` 输出事件 JSON，主任务继续。不得把“尝试写盘”描述成“已经持久化”。

## 3. 晋升生命周期

```text
观察 / 失败 / 灵感
  ↓
hypothesis ──独立结果核验──→ candidate
                               │ 两个独立 context 的支持案例
                               │ + 实际负例 + 真实使用结果 + 回归
                               ↓
                             shadow ──影子案例 + 回归──→ canary
                                                             │ 真实小范围结果
                                                             │ + 用户明确批准
                                                             ↓
                                                          active
```

门禁使用 `plugins/evolution-gate/scripts/gate.py`，提案必须包含：

```json
{
  "proposal_id": "pattern-example",
  "kind": "pattern",
  "state": "candidate",
  "target": "patterns.md#example",
  "scope": "明确适用边界",
  "support_case_ids": ["case-a", "case-b"],
  "negative_case_ids": ["case-n"],
  "counterexample_case_ids": [],
  "counterexample_resolutions": {},
  "expected_effect": "减少哪类错误",
  "guardrail_metrics": ["task_success", "false_positive", "cost"],
  "rollback_to": "v1.2.1"
}
```

回归报告必须绑定基线、候选版本和测试集，列出本次选择、实际通过与失败案例。shadow 实验可按 [shadow.md](shadow.md) 使用 smoke／related 降低等待和重复计算；进入 canary／active 必须使用 full 回归，且 `selected_case_ids` 等于实际通过／失败案例并集。用 `gate.py record-regression` 写入 `wiki/regressions/`，门禁可直接回读同一 Markdown。门禁通过只表示**有资格进入下一状态**，不证明结论永远正确，也不会自动修改文件。它是最低证据门槛；触及 L3/L2/L1 时仍需满足 `meta.md` 的更高稳定性要求。canary/active 还需用户批准或 `autonomy.md` 定义的有效委托。

## 4. 反例、过拟合与回滚

- **反例优先于叙事**：历史反例是 `validated-failure` 时，不能用一段解释将其排除。必须用新的验证成功案例建立 `counterexample_resolutions`，并把新案例放入回归。
- **限制适用范围**：反例只证明某边界下失效，不必然证明整个模式无用。可以缩小 `scope`，但缩小后仍需重新验证，不能靠改名保留原结论。
- **警惕同源样本**：同一任务的多次自评不构成交叉验证；支持案例至少覆盖两个独立 `context`。
- **失败可降级**：active 模式出现生产失败时，记录反例并降为 candidate 或 deprecated；保留原案例和版本关系。
- **回滚优先于补丁堆叠**：无法定位是模式、路由还是本体导致失败时，先回到 `rollback_to`，再以单一变量做影子验证。
- **拒绝同样是结果**：rejected 提案保留拒绝证据，防止相同噪音周期性复活。

## 5. 自动应用边界

| 类型 | 例子 | 应用规则 |
|---|---|---|
| `nonbehavioral` | 错别字、不影响语义的格式 | 回归通过后可自动；仍需回滚信息 |
| `pattern` | 新模式、适用范围、模式晋升 | 门禁分级；canary/active 人工批准或有效委托 |
| `route` | 场景选择、能力路由、重路由条件 | 正负例回归；canary/active 人工批准或有效委托 |
| `trigger` | description、激活条件、负例条件 | 触发回归；canary/active 人工批准或有效委托 |
| `protocol` | 公理、七段流程、证据契约、目录结构 | 全量评审；生产晋升只能逐次人工批准 |

**示例、措辞和参考数值不天然属于 nonbehavioral。**只要可能改变模型行为，就按对应行为类型处理。

## 6. 版本与发布

- 本地测试、影子运行和 GitHub 发布是三个不同状态；本地门禁通过不代表已经发布。
- 发布前确认技能 `VERSION`、发布说明、包内容和候选版本一致；根目录说明若存在重复版本信息，应生成或移除，避免漂移。
- 每次本体变更记录基线、候选、回归报告和回滚版本。用户明确要求发布后才执行 GitHub 写操作。
- 发布后继续收集生产结果；发布不是证据链终点。
