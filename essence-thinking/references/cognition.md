# 从当前决策选择能力

**先说清眼下要改变的决定。** 一次只处理会改变下一步的缺口。能力由它产生的可检查结果定义。可以重用上次的输出，用户指定的顺序、权限和安全条件始终优先。

~~~mermaid
flowchart LR
  Q((当前决定)) --- A[Explore · 找到原文]
  Q --- B[Strip · 划清边界]
  Q --- C[Stack · 竞争解释]
  Q --- D[Extract · 可迁移关系]
  Q --- E[Network · 组合实现]
  Q --- F[Consolidate · 反例验证]
  Q --- G[Evolve · 候选经验]
  A -.材料用途.-> B
  B -.反向假设.-> C
  C -.寻找差异.-> F
  F -.定位缺口.-> A
  F -.推翻前提.-> B
  E -.最小试验.-> F
  D -.局部复用.-> E
  G -.有条件召回.-> C
~~~

虚线是示例，任何节点均可作为入口。每次组合共享一个可复核结果，完成后用新事实重选。不要为展示能力逐项写报告。只记录决定、依据、反例和结果。

| 当前缺口 | needs 值 | 组合与退出依据 |
|---|---|---|
| 哪份原文决定结论 | facts | Explore，找到当前版本或注明不可得 |
| 输入究竟起什么作用 | boundary | Strip，明确角色和允许动作 |
| 是否存在另一种解释 | alternative | Stack，提出预测不同的解释。验证时与 check 组合 |
| 哪个机制能跨案例迁移 | pattern | Extract，说明成立条件及不适用反例 |
| 如何构成一个可执行方案 | design | Network，给出最小操作及回退条件 |
| 已有成果能否通过验收 | check | Consolidate，实际比对一次正例和一次反例 |
| 是否值得下次复用 | retain | Evolve，验收后只登记候选，晋升仍由进化门禁判断 |

## 何时发散，何时收敛

1. 已有 A、B 两种办法时，选同一输入让它们给出不同预测。若不能区分，优先更便宜且可逆的方案。C 默认暂存。C 揭示越权风险、推翻前提或改变试验结果时，明确理由并调整候选顺序。
2. 有可运行的 probe 后停止扩展方案，先实测。失败时只重开与反例有关的解释。连续相同失败且依据、观察和反例没有变化，暂停重复尝试，报告缺少什么。新证据到来再重开。
3. 通过当前验收后结束这一决定。不得为完成流程强行沉淀。发现新风险时修订对应验收并复测。一个反例只支持局部修正。
4. 旧经验由 essence_project 的 query 或 et_log.py --load 按需召回。核对它当时的前提、今天的差异及可推翻它的观察。命中记忆不能替代用户授权和本轮验证。

## Codex 与 DSH 使用同一输入

简单问题直接按表判断。复杂项目由 Agent 将自然语言整理成下列 JSON，用户无需手填。Codex 可从 Skill 根执行 python plugins/task-strategy/scripts/cognition.py --state state.json 做只读预览，或为 strategy.py 增加 --cognition state.json。预览没有真实验收结果，不能据此宣告完成。已有 DSH 项目则由插件根据证据决定是否结束。

~~~json
{
  "needs": ["alternative", "check"],
  "materials": {
    "manifest": {"role":"scope","use":"filter"},
    "records": {"role":"source","use":"extract","basis":"用户授权处理清单内的资料"}
  },
  "ideas": ["按名字归并", "按业务身份归并", "增加语义评分"],
  "practice":"ops"
}
~~~

在原生工具 essence_project 的 event JSON 字符串里，把上面的对象作为 cognition，与 base、why 同级。首次还要提供 rules.goal。后续只传变化字段。needs 与 ideas 整组替换，清空用 []。materials 按稳定 ID 更新，变更时重述 role 与 use。probe 设为 null 取消。收到确认再修改规则，纯讨论只预览。压缩后先无参恢复，查看 route.active、mode、parked、blockedMaterials、changed 和 blocked。已有主任务时，暂停只针对受影响的判断。

~~~json
{"base":1,"why":"找到能区分两种办法的样本","cognition":{"needs":["check"],"probe":{"sample":"同名但业务不同的两条记录","accept":"保留两个业务身份","reject":"按同名合并"}}}
~~~

实际运行后，按 project.md 另交 results。反例结果要记录可定位的独立证据。收到 blocked 或 hold 不得宣告完成。遇到旧 probe 已不适用先更新或清空，不能用旧数据验收新目标。

## 材料角色与边界

| role | 允许的 use |
|---|---|
| scope 范围 | read、filter、audit |
| constraint 约束 | read、validate、audit |
| reference 参考 | read、compare、audit |
| test 验证样本 | read、validate、audit |
| source 内容来源 | read、extract、index、audit |
| unknown 未定 | read |

“先读清单确定范围”默认 scope/filter。角色未定时保留不确定性。若同一文件兼具多个用途，按片段分配不同 ID。转作 source 或提取、入库需填写 basis，回查明确授权。登记器能阻止已登记的越界用途通过验收，不能代替实际摄取系统的权限控制。遗漏或虚构角色需要对照真实输入检查。

## 让做事也能带来学习

有学习意图才打开 practice。ops 先预测故障层，给一条安全的只读操作和判读方法；dev 先预测边界行为，给一个可以亲自补完的小函数或测试。保留用户实操机会，不为教学中断交付。只记录亲手验证的结果，不能把阅读过解释当成已经掌握。off 关闭。

画布应显示业务决定、证据与反例，避免保存完整聊天、隐私内容或内部推演。可直接打开完整包中的 canvas.html 查看合成示例。
