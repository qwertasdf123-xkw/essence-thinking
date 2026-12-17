---
name: redline-check
triggers: 准备把思维报告写进 .essence/wiki/cases/；评审一份含本质／选型／闭环／结论的报告；怀疑报告只是"看起来很成功"；合并或晋升前需要一次不看模型脸色的红线筛查
---
# redline-check · 思维质量红线的确定性筛查

## 职责

把 SKILL.md「思维质量红线」和元原则里可以文本化的条款，变成不依赖模型判断的检查：

| 红线原文 | 公理／元原则 | 规则 id |
|---|---|---|
| 每个"本质"都必须能指认它描述了哪两个事物之间的什么关系 | 公理 3 分层本质 | `essence-entities` / `essence-relation` |
| 每个架构选型必须给出一个类比依据 | 公理 2 设计思维 | `analogy-missing` |
| 每个闭环方案必须指出"如果拿掉哪一环，闭环就断" | 公理 5 拼装闭环 | `loop-incomplete` |
| 每个结论必须有事实锚点 | 元原则 事实是一切 | `missing-anchor` |
| 没有独立证据就标 unverified，禁止伪成功 | 元原则 结果独立于流程 | `unverified-success` |

**只筛查，不裁决。** 脚本不修改报告、不写任何文件、不联网、不调用模型。判定全部是启发式：误报（把合格报告判成违规）和漏报（放过违规）都在预期之内——它是筛网，不是法官。blocking 也不是否决权，最终判断仍归 Agent 与用户。

## 输入

三种互斥的输入模式，路径写 `-` 表示从 stdin 读取：

- `--report <file.md>`：Markdown 思维报告（`.essence/wiki/cases/*.md` 的正文形态）。
- `--case <file.md>`：案例文件。优先从 `<!-- ESSENCE-CASE-BEGIN -->` 到 `<!-- ESSENCE-CASE-END -->` 标记里取 JSON 契约块（与 `scripts/et_log.py` 写入的格式一致）；没有标记时退化为"全文唯一的 json 代码块"。契约按 kind 覆盖正文，正文补契约的空。
- `--json <file.json>`：结构化契约。**契约模式是确定性的**：显式给出的 entities / relation / analogy / anchor / weakest_link 优先于启发式。

契约 schema（键支持中文别名；外面包一层 `sections` 也可以）：

```json
{
  "schema_version": 1,
  "essence": [{"text": "请求路径与缓存层之间是依赖关系", "entities": ["请求路径", "缓存层"], "relation": "依赖"}],
  "choices": [{"name": "方案 A：Redis 缓存", "analogy": "像厨房的冰箱"}],
  "loop": {"input": "读请求", "transform": "查缓存", "output": "命中率", "verify": "灰度曲线", "distill": "写入 wiki", "weakest_link": "拿掉产出就断"},
  "conclusions": [{"text": "回源 P99 下降", "anchor": "scripts/bench.py:88"}],
  "success": {"claimed": true, "independent_verification": ".essence/wiki/metrics/cache-hit.md"}
}
```

et_log.py 写的案例契约（`case_id` / `outcome` / `chain` / `independent_evidence`）会被自动识别并映射：chain 按 `→` 切成本质层级，expected_result / observed_result 进结论，outcome=validated-success 视为声明成功。

**章节定位**：按标题匹配同义词，编号（"四、"、"3."）与加粗不参与匹配；同一 kind 的多个章节合并检查。

| kind | 接受的标题同义词 |
|---|---|
| 本质 | 本质、本质卡片、层级链、共性抽象、essence |
| 选型 | 选型、技术选型、架构方案、技术方案、choice、selection |
| 闭环 | 闭环、逻辑闭环、拼装、loop |
| 结论 | 结论、核心结论、判断清单、conclusion |
| 证据 | 证据、独立核验、独立验证、verification |
| 类比 | 类比、analogy |

## 输出

stdout 一份 JSON：

```json
{
  "schema_version": 1,
  "checked_at": "2026-12-12T13:17:17+08:00",
  "source": ".essence/wiki/cases/x.md",
  "mode": "report | case | json",
  "checks_run": ["essence-entities", "essence-relation", "..."],
  "violations": [{"rule": "essence-entities", "section": "本质", "detail": "...", "severity": "blocking", "excerpt": "..."}],
  "summary": {"blocking": 1, "warning": 0, "passed": false}
}
```

- `checks_run` 只列真正跑了的规则：章节缺失时不假装检查过。
- `--format text` 输出等价短摘要（中文，除中文外只用 GBK 可编码字符；不打印勾、星、emoji 这类控制台里编不出的符号）。
- 数据错误时 stdout 仍是合法 JSON，多一个 `error` 字段。

**退出码（沿用 evolution-gate 的纪律）**：`0` 无阻断项；`2` 至少一条阻断项；`1` 数据错误（文件缺失／不可读、JSON 解析失败、案例无契约块）。`--strict` 把 warning 也当阻断（退出码 2），用于"证据不全就别提交"的场景。

## 规则与启发式（含已知误报模式）

### R1 `essence-entities`（blocking）
本质陈述必须指认至少两个**不同**事物。实体来源：`「」『』“”‘’《》` 引号内与反引号内的片段（强信号；长引语再按连接词拆），加上正文里按连接词（与／和／及／在／由／从／对／让／使／受…）切出的 2–12 字中文片段、拉丁词（Redis、Postgres）。重复出现只算一个；关系词本身不算实体。

**误报模式**：把一句短描述（不超过 12 字）当成一个事物，可能让单实体陈述"凑够两个"。例如 `本质：缓存是加速器` 会算出"缓存／加速器"两个，因而放过。超过 12 字的无引号从句直接丢弃——宁可漏报。

### R2 `essence-relation`（blocking）
同一陈述里必须出现关系指示词：是／为／属于／依赖／决定／导致／引起／使得／关系／约束／边界／介于／基于／支撑／源于／之间／关联／耦合／影响／限制／构成／组成／包含／形成／产生等。判定在**原始句子**上做（`本质是X` 的系词也算关系），单字词要求前面不是否定／转折字，避免把"不是""但是"当成关系。

**误报模式**：多字关系词做子串匹配，"影响力"这类词会带出关系词，导致该报的句子被放过（漏报）。

### R3 `analogy-missing`（blocking）
选型章节逐条检查：条目里要出现 类比／如同／好比／犹如／类似／相当于／analogy，且**正文非空**（"类比："后面什么都没有算缺；只剩标点也算缺）。也接受专门的"类比"章节里点名该选型的那一行。契约模式下直接看 `analogy` 字段。

**误报模式**：把"这不是类比问题"里的"类比"当成类比；选型用表格时，整行单元格拼接成一条检查。

### R4 `loop-incomplete`（blocking）
闭环章节必须覆盖五要素（接受同义词）并写出最弱一环：

| 要素 | 同义词 |
|---|---|
| 输入 | 输入／起点 |
| 变换 | 变换／过程／步骤 |
| 产出 | 产出／输出／结果 |
| 验证 | 验证／核验／验收 |
| 沉淀 | 沉淀／回写／归档 |

要素判定分两档：先找"定义式"行（`输入：…`、`- 输出 是…`、`### 验证`）；只要有一处定义式命中，就按定义式严格判定，散文里顺口提一句不算。整节都是散文风格时退回关键词宽松判定，但排除最弱一环那一行（"拿掉产出"不能证明"产出"要素存在）。
最弱一环：出现 拿掉／去掉／移除／砍掉／最弱／薄弱／脆弱／哪一环／断链／断了 之一。

**误报模式**：把"结果"当作"产出"的同义词时，一句"结果是失败的"可能被算成有产出；定义式与散文混写的章节，散文那一行会被判缺失。

### R5 `missing-anchor`（blocking）
结论章节逐条检查事实锚点，接受：URL、`路径:行号`、带扩展名的文件路径、反引号代码记号、`证据：…` 这类显式标签（标签前面不能是中文，避免"无证据"算数）、带单位的数据点（92%／420ms／42 行）、含数字的引号数据。契约模式下看 `anchor` 字段。

**误报模式**：没有单位的裸数字（"版本 7.2"）不算锚点；中文里夹英文的"见下文"不算；反过来，"P99"这类带数字的专名可能被误判成数据点。

### R6 `unverified-success`（blocking）
全文声明成功（成功／验证成功／已通过／测试通过／validated-success／PASS）却找不到独立核验引用（独立核验／独立证据／独立验证／independent…）时报警。
细节：紧跟"不／未／没／非／无／无法／不能／尚未"的成功不算声明；"成功率／成功数"是度量不是声明；**证据值本身必须不是一句"成功了"且没有锚点**——把"本次改造已验证成功"写在"独立核验"标题下面，不构成证据。

**误报模式**：把"生产上成功过一次"当作历史事实而非声明时仍会报警；把 PASS 当普通英文词时同理。

### W0 `section-absent`（warning）
四个必需章节（本质／选型／闭环／结论）缺席时各报一条 warning：章节不在就无法核验，不判违规也不假装通过。闭环章节存在但要素缺失才是 blocking。`--strict` 可把 warning 升为阻断。

## 预算

PLUGIN.md 约 1.4k tok（按需加载，不常驻）；check.py 单文件纯标准库，单次运行与报告长度线性（正则加一遍扫描），100KB 报告耗时小于 0.2 秒，无网络、无模型调用、不额外占上下文。

## 与本体关系

依赖 SKILL.md 的：五大公理（2／3／5）、元原则（事实是一切、结果独立于流程）、思维质量红线条目、ESSENCE 报告结构（本质／选型／闭环／结论）。
**本体没有它仍然完整**：红线本来就是散文约束，插件只是把其中可文本化的部分自动化；移除本插件不改变任何协议，也不产生新的必读文件。本插件不参与晋升判定（那是 evolution-gate 的职责），它的 blocking 不自动阻断任何流程。

## 用法

```bash
# Markdown 报告
python plugins/redline-check/scripts/check.py --report .essence/wiki/cases/2026-12-12-xxx.md

# 案例文件（自动取契约块），人类可读摘要
python plugins/redline-check/scripts/check.py --case .essence/wiki/cases/2026-12-12-xxx.md --format text

# 结构化契约，从 stdin
echo '{"essence": []}' | python plugins/redline-check/scripts/check.py --json -

# 证据不全就别提交
python plugins/redline-check/scripts/check.py --report r.md --strict

# 测试
python -m unittest discover -s plugins/redline-check/tests -v
```
