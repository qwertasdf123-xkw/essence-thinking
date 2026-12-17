# 多轮语境与证据适用性

## 恢复当前决策
在可见对话、获准快照和原材料中找仍生效的陈述。把“曾询问是否可做”保留为问题，把“决定采用”记为约束，把“可能更好”保留为假设或偏好。新要求只替换明确改变的部分。一个新目标另开契约。旧上下文不可见时指出最小缺口，不能从主题名称恢复细节。
- 目标视角：输出要帮助谁做什么判断？哪个指标能在任务失败时仍变好？
- 用途视角：同一片段可以作为哪些主张的依据？例如学校目录可证明课程已列出，不能单凭并列推断先修顺序。按片段区分规范、描述、案例、实测和导航。
- 身份与粒度：同一内容的不同表达共享规范标识，保留各自来源。部分重合拆到命题，条件、适用范围或版本不同不得直接折叠。身份未知不强行合并或制造两者的关系。
- 关系视角：检查方向、条件、动作、连接两端与反例。局部证据可支持局部判断，跨层推断需另有明确桥接依据。区分规范要求与观察到的结果。
- 验收视角：先用一个会让表面指标改善但目标受损的负例，检查规则能否拒绝它。对等效表达改名后语义应稳定，替换适用条件时判断应随之改变。

## 可执行接口
以下命令从 skill 根目录运行。上下文和证据只在获准位置保存，使用简短引用。首次以 --context-delta 输入完整已知项，后续只提交变化。
```
python plugins/task-strategy/scripts/strategy.py --task "组织课程" --scene design --confidence high --rationale "目标明确" --context-delta items.json --out route.json
python plugins/task-strategy/scripts/strategy.py --contract route.json --scene analysis --confidence medium --reason "先判明关系" --out next.json
python plugins/task-strategy/scripts/strategy.py --contract next.json --review-claims claims.json
```
items.json 示例
```json
{"g":{"kind":"goal","text":"识别课程顺序","anchor":"turn1"},"u":{"kind":"use","text":"先修要求","anchor":"turn2","roles":["requirement"],"level":"course","distinct":true}}
```
claims.json 示例
```json
[{"use":"u","level":"course","claim":"B 要求先修 A","canonical_ids":["A","B"],"checks":{"g":{"anchor":"turn1","basis":"要求明确指向 B 的先修课程","pass":true}},"conflict":false,"evidence":[{"role":"requirement","level":"course","anchor":"B#2","basis":"B 的必修前提为完成 A"}]}]
```
kind 还可为 constraint、test、preference、assumption、question。每个 goal、constraint、test 在 checks 中引用当前 anchor。整批验收项给出指向批次验证结果的依据，不根据单项推测批次已通过。组合使用条件应逐项核验，roles 表示可选证据类型。更新同一键需 replaces 指向旧 anchor，填写新 anchor 和 reason，明确撤销时带 retired=true。旧契约缺少语义条目，需从实际可见材料补录。
退出 1 表示 review，按 issues 的零起始行号处理；退出 0 仍需按原文独立核实。脚本只校验已编码的规则、类型和标识，无法自行读懂对话、辨别伪造来源、识别等义改写或检验未编码的约束。对于未接入本脚本的宿主，这些动作依赖 Agent 执行。
