---
name: shadow-runner
triggers: 主任务不应等待影子实验；候选只需验证受影响阶段；需要按 smoke／related／full 选择待执行回归
---
# shadow-runner · 非阻塞影子队列与分层实验

## 职责

把正式结果与候选实验解耦。`enqueue` 只持久化不可变任务快照，不调用候选；`run` 由调用方在停顿点、后续调用或 CI 显式触发。脚本不自动晋升、不修改生产模式，也不把执行完成当作真实成功。

## 任务契约

```json
{
  "job_id": "shadow-example",
  "task": "验证候选网络设计",
  "context": "design-context-a",
  "proposal_id": "pattern-example",
  "baseline": "v1.4.0",
  "candidate": "candidate-v1",
  "changed_stages": ["Network"],
  "expected_result": "候选输出满足预定外部验收条件",
  "payload": {"question": "..."},
  "shared_state": {"Strip": "已确认的变更前结果"},
  "baseline_result": {"Consolidate": "当前 active 的结果"},
  "expires_at": "2026-12-31T23:59:59Z",
  "timeout_seconds": 60
}
```

从最早变更阶段运行到 `Consolidate`，复用变更前的 `shared_state`，不重跑完整前缀，也不自动执行会沉淀状态的 `Evolve`。例如只改 `Network` 时执行 `Network → Consolidate`；只改 `Consolidate` 时不重跑前五段。

## 用法

```bash
# 主链路：只入队，候选不会运行
python scripts/shadow.py enqueue --workspace <项目> --job job.json

# 停顿点／后续调用／CI：显式消费，默认最多一个任务
python scripts/shadow.py run --workspace <项目> --adapter adapter.py --max-jobs 1

# 查看 queued/running/completed/failed/error/timeout/expired
python scripts/shadow.py status --workspace <项目>

# 只生成回归待执行计划，不代表已经通过
python scripts/shadow.py plan-regression --suite suite.json \
  --tier related --changed-stages Network,Consolidate
```

适配器由 `run` 调用者明确指定，每个阶段收到 stdin JSON，并以 JSON 对象回答。`{"output": ...}` 表示阶段输出；`{"hard_failure": true, "observed_result": "..."}` 触发提前终止并记录失败。适配器非零退出、超时或输出非法记为基础设施 `error/timeout + abandoned`，不能伪装成候选领域反例。

所有正常完成的 shadow 仍写为 `unverified`。要支持晋升，必须另用 `et_log.py --mode shadow` 写入带外部测试、用户验收等独立证据的 `validated-success` 案例。

## 分层回归

- `smoke`：仅 `mandatory: true` 的轻量契约与关键历史反例。
- `related`：smoke 加上 stages 与本次执行阶段相交的案例。
- `full`：套件全部案例；进入 canary／active 的回归报告必须是此层。

`plan-regression` 输出的 `verdict` 固定为 `not-run`。执行后另行生成包含实际 `passed_case_ids`／`failed_case_ids` 的报告；`record-regression` 要求 `selected_case_ids` 与二者并集完全一致。

## 副作用边界

适配器在临时工作目录运行，相对路径写入随目录清理；但脚本无法阻止绝对路径、网络或进程级副作用。调用方必须只接入只读或已隔离适配器。高风险写入不能借 shadow 获得生产授权。

## 存储与重审

任务、结果和追加事件位于 `.essence/shadow/`；执行摘要同时进入 Wiki 案例。过期任务不执行候选。持续后台消费需要外部调度器，本插件不是守护进程。

重审触发器：当队列长期积压、候选版本过期、适配器产生副作用，或 related 回归频繁漏掉后续 full 失败时，停止自动消费并复核选择策略。
