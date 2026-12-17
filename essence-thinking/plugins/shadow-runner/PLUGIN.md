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

`job_id` 只能包含字母、数字、点、下划线和连字符，不得以点／空格结尾，也不得是 Windows 保留设备名（`CON`／`PRN`／`AUX`／`NUL`／`COM1..9`／`LPT1..9`，带扩展名同样拒绝）。否则任务、结果与 claim 文件名无法在 Windows 上创建。

## 超时语义：`timeout_seconds` 是任务预算，不是每阶段预算

- 任务开始（认领并写入 `running`）时计算 `deadline = now + timeout_seconds`，每个阶段只拿到**剩余预算**；剩余预算耗尽时不再启动新阶段，已启动的阶段按剩余时间终止。
- 任一阶段超过剩余预算即被终止，任务记为 `status=timeout`、`outcome=abandoned`，`error` 为 `adapter-timeout` 或 `job-timeout-budget-exhausted`。因此六阶段任务不会跑出六倍预算。
- 结果里的 `timeout_mode` 记录实际模式（`job-budget`），`timeout_seconds` 记录预算值。
- **向后兼容**：如果任务文件显式携带 `timeout_seconds_per_stage`（入队时也可传），则按旧式「每阶段独立预算」执行，`timeout_mode` 记为 `per-stage`，不再受 `timeout_seconds` 的总预算约束。这是显式选择，不是默认行为。

## 认领、过期回收与崩溃回收

- 认领用 `<jobs>/<job_id>.claim` 的独占创建（`O_CREAT | O_EXCL`）实现：并发的两个 `run` 只有一个能创建成功，另一个把该任务记为 `skipped`（`reason=claimed-by-other-run`）。
- claim 年龄超过「任务 `timeout_seconds` + 30 秒宽限」即视为过期（`CLAIM_STALE_GRACE_SECONDS`）。过期 claim 先被原子搬到唯一墓碑文件再独占重建，事件流记录 `reclaimed`；搬运与创建之间的竞争由独占创建裁决，因此不会有两个运行同时持有同一任务。
- 每次真正执行都会让 `attempts` +1，写进任务文件与结果。
- `run` 启动时先扫描滞留在 `running` 的任务：claim（或 `started_at`）年龄超过同一阈值时判为崩溃遗留，改记为 `status=timeout`、`outcome=abandoned`、`failure_detail=timeout-crashed`，结果里保留 `attempts`，事件流记录 `timeout-crashed`。claim 仍然新鲜的 `running` 任务视为他人正在执行，不回收。
- 执行结束后释放自己持有的 claim（按 `run_id` 校验，不会误删他人锁）；执行中的内部异常也会落到 `error + abandoned`，不让任务永远停在 `running`。

## 适配器执行规则

适配器由 `run` 调用者显式指定，每个阶段收到 stdin JSON，并以 JSON 对象回答。

- 路径以 `.py` 结尾：用当前解释器启动（`sys.executable <adapter> `），适配器自己不需要可执行位。
- 其他扩展名：**直接执行该文件**（POSIX 需要可执行位；Windows 上 `.exe`／`.bat`／`.cmd` 由系统加载）。这样可以用非 Python 适配器（编译好的测试桩、批处理包装器）。
- `{"output": ...}` 表示阶段输出；`{"hard_failure": true, "observed_result": "..."}` 触发提前终止并记为领域失败。
- 适配器非零退出、输出不是合法 JSON、进程无法启动、超时：一律记为基础设施 `error`／`timeout` + `abandoned`，**不得**伪装成候选领域反例。

**安全边界**：适配器是调用方提供的任意代码。临时工作目录只约束相对路径写入（且在把 `0700` 映射成不可写 ACL 的 Windows 主机上连这层约束都可能失效），**不是沙箱**；绝对路径写入、网络访问、进程级副作用都拦不住。调用方必须自己保证适配器只读或已在外部隔离（容器、低权限账户、只读挂载）。高风险写入不能借 shadow 获得生产授权。

## 失败字段与证据语义（不伪造独立证据）

| Shadow 状态 | 案例结果 | 能证明什么 |
|---|---|---|
| `completed` | `unverified` | 候选执行结束；尚不能支持晋升 |
| `failed` | `validated-failure` | 适配器观察到硬性失败；保留为反例 |
| `error`／`timeout` | `abandoned` | 基础设施未完成，不冒充领域反例 |
| `expired` | 不执行候选 | 旧候选或输入不再值得消耗预算 |

硬失败时：

- `outcome` 仍是 `validated-failure`（领域结论不变），但 `independent_evidence` 固定为空数组——适配器的自我断言不是独立核验。
- 失败本身记在 `adapter_failure`（`stage`／`kind=adapter-hard-failure`／`source=adapter-self-report`／`observed_result`）和 `failure_detail` 里；`evidence_source` 标记为 `adapter-self-report`。
- 写 Wiki 案例时，因为没有独立证据，案例降级为 `unverified` 并附一条 `negative_check`（「适配器自述硬失败，未取得独立核验；不得据此支持晋升」）。`et_log.py`／`gate.py` 对 `validated-*` 要求非空 `independent_evidence`，所以不能用适配器自述去满足晋升门禁。

所有正常完成的 shadow 仍写为 `unverified`。要支持晋升，必须另用 `et_log.py --mode shadow` 写入带外部测试、用户验收等独立证据的 `validated-success` 案例。不得把原执行报告原地改写成成功。

结果文件 schema 升到 `schema_version: 2`：新增 `evidence_source`／`adapter_failure`／`failure_detail`／`timeout_mode`／`warnings` 等字段，原有字段语义不变。任务文件仍为 `schema_version: 1`，只新增可选字段（`timeout_seconds_per_stage`、`outcome`、`error`、`abandon_reason`）。

## 损坏任务与清理失败

- 单个任务文件损坏（非法 JSON／非对象／非 UTF-8）只影响它自己：记为该 `job_id`（取文件名主干）的 `abandoned(data-error)` 结果，事件流记录 `data-error`，其余任务照常执行。原文件保持不动，便于人工修复，因此每次运行都会再次报出该数据错误。
- `status` 命令同样逐文件容错，损坏文件计入 `by_status["data-error"]`。
- 临时工作目录清理失败（Windows 上适配器遗留句柄常见）不算任务失败：警告写进结果的 `warnings` 数组，任务状态与退出码不受影响。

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

## 退出码契约

| 退出码 | 含义 |
|---|---|
| `0` | 正常结束：任务正常完成（`unverified`）、领域级硬失败（`validated-failure`）、过期跳过、被他人认领而跳过，以及 `status`／`plan-regression`／`enqueue` 成功 |
| `2` | 基础设施失败或数据错误：任一任务 `error`／`timeout`／`abandoned`、损坏任务文件、适配器不可用、参数或 JSON 校验失败 |

区分原则：**领域级硬失败是候选的真实结论，属于正常结果（0）；只有基础设施未完成才是 CI 该报警的失败（2）。** `run` 在退出码非 0 时仍把完整 JSON 打印到 stdout，并在 stderr 追加一条含 `failed_job_ids` 的错误摘要。CI 直接看退出码即可，不必解析 stdout。

## 分层回归

- `smoke`：仅 `mandatory: true` 的轻量契约与关键历史反例。
- `related`：smoke 加上 stages 与本次执行阶段相交的案例。
- `full`：套件全部案例；进入 canary／active 的回归报告必须是此层。

`plan-regression` 输出的 `verdict` 固定为 `not-run`。执行后另行生成包含实际 `passed_case_ids`／`failed_case_ids` 的报告；`record-regression` 要求 `selected_case_ids` 与二者并集完全一致。

## 存储与重审

任务、claim、结果和追加事件位于 `.essence/shadow/`（`jobs/`、`jobs/*.claim`、`results/`、`events.jsonl`）；执行摘要同时进入 Wiki 案例。过期任务不执行候选。持续后台消费需要外部调度器，本插件不是守护进程。

重审触发器：当队列长期积压、候选版本过期、适配器产生副作用、崩溃回收频繁触发，或 related 回归频繁漏掉后续 full 失败时，停止自动消费并复核选择策略。
