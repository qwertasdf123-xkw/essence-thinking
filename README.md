# essence-thinking · 本质思维引擎

[![Release](https://img.shields.io/github/v/release/qwertasdf123-xkw/essence-thinking)](https://github.com/qwertasdf123-xkw/essence-thinking/releases)

> **无限进化，你想即所得。**

将个人思维方法论工程化为可自进化的思考中枢：元体系闭环 + 状态外化 + 能力路由 + 证据驱动进化，可与任意 skill / pipeline 无限叠加闭环。

A self-evolving thinking-orchestration skill: meta-layer closed loop, state externalization, skill routing and evidence-driven evolution. Stack it with any skill or pipeline to close the loop.

## 五大思维公理（Five Axioms）

1. **共性抽象** — 知识与知识之间有共性；把握整体关系即可批量掌握可复用知识。
2. **设计思维** — 架构演变 = 大方向 × 技术组合；类比对比 + 本质原理 + 特性分析得最优解。
3. **分层本质** — 逻辑思维的本质是事物间的关系；本质叠加，逐层下钻。
4. **思维进化** — 灵感来自思维过程；从事物本身出发；随时进化框架。
5. **拼装闭环** — 架构的作用不是复用功能，而是形成逻辑闭环。

**元原则**：事实是一切 · 辩证取舍（先正评，再攻击，后取舍） · 结果独立于流程（流程 PASS ≠ 真实成功）

## 核心机制

- **[ESSENCE 七种能力](essence-thinking/references/cognition.md)** 按当前缺口选择和组合。双击完整包的 Open-Canvas.cmd 选择项目，或运行 python sidebar.py --workspace . --open 查看实时状态。打开 canvas.html 切换合成示例或读取项目快照。
- **元体系**（meta.md）：事实→元原则→元逻辑→方法→产物五层结构，层间双向闭环，越深层修订门槛越高。
- **知识 wiki 层**：`cases/`（双通读案例事实源）· `regressions/`（可回放正负例）· `inbox/`（原料）· `moc/`（索引）· `snapshots/`（项目快照）。上下文是可丢弃缓存，思维状态永不丢。
- **证据驱动进化**（self-evolve.md）：结论经案例与门禁逐级晋升 `hypothesis → candidate → shadow → canary → active`；单次成功不写回本体。
- **分级自治**（autonomy.md）：A0 仅观察 / A1 知识自治 / A2 实验自治 / A3 限定委托；引擎不能自行签发或扩大授权。
- **非阻塞 Shadow**（shadow.md）：主链路只入队不等待；只重跑受影响链路；smoke／related／full 分层回归，晋升必须 full。
- **旁路沉淀**（side-channel.md）：分支思路 ≤20 秒捕获，主线停顿点批量消费——跃迁发生且无感知。
- **Skill 路由层**：判断 → 寻址 → 加载 → 预算 → 收割，按共性定位能力，越委托越强。
- **产出协议**（report.md）：人机双通读思维报告——正文给人看，JSON 契约块供机器恢复。
- **软约束插件**（plugins/）：context-guard · snapshot-restore · router-scan · release · task-strategy · evolution-gate · shadow-runner。

## 目录结构

```
essence-thinking/
├── SKILL.md              # 主协议（七种能力 + 元原则 + 各层接口）
├── references/
│   ├── philosophy.md     # 五大公理展开
│   ├── meta.md           # 元体系：五层结构与闭环
│   ├── self-evolve.md    # 证据驱动进化协议（案例 + 门禁）
│   ├── autonomy.md       # 无中断进化与分级自治（A0~A3 + 委托策略）
│   ├── shadow.md         # 非阻塞 shadow 与分层回归
│   ├── side-channel.md   # 旁路沉淀协议
│   ├── report.md         # 产出报告协议（人机双通读）
│   ├── plugins.md        # 软约束插件化规范
│   ├── pipeline.md       # pipeline 集成 + dev-pipeline 互操作
│   ├── wiki.md           # wiki 层协议
│   ├── routing.md        # 路由层协议与上下文预算
│   ├── task-routing.md   # 任务策略契约与重路由
│   └── evolution.md      # 自进化体系详规
├── plugins/              # 软约束插件（各含 PLUGIN.md + scripts/）
│   ├── context-guard/    # 上下文预算守卫
│   ├── snapshot-restore/ # 思维状态恢复引导
│   ├── router-scan/      # 本机 skill 索引扫描
│   ├── release/          # 打包发布流水线
│   ├── task-strategy/    # 任务场景策略（9 个策略 json）
│   ├── evolution-gate/   # 证据、Wiki 回归与晋升门禁
│   └── shadow-runner/    # 非阻塞影子队列与分层实验
└── scripts/
    └── et_log.py         # 进化库写入工具（日志/模式/补丁/快照）
```

## 安装

下载 [最新 release](https://github.com/qwertasdf123-xkw/essence-thinking/releases) 中的 `essence-thinking.skill`，在 Kimi Work 中安装，或将 `essence-thinking/` 目录放入你的 skills 目录（如 `~/.kimi/skills/` 或项目 `.agents/skills/`）。

### DeepSeek Harness 原生安装

从 [v1.6.0-rc.27](https://github.com/qwertasdf123-xkw/essence-thinking/releases/tag/v1.6.0-rc.27) 可下载 **essence-suite.zip** 按 [整包说明](INSTALL.md) 安装。单独安装可下载 **essence-dsh.zip**，解压后先运行 python verify.py，再按[安装说明](使用说明.md)注册 profile。正常启动 DSH，无需旧版启动脚本。

## 版本

- **v1.6.0-rc.27** · [按宿主授权区分记忆与页面动作](essence-thinking/releases/v1.6.0-rc.27.md)。
- **v1.6.0-rc.26** · [按当前决定复核证据，支持显式重查](essence-thinking/releases/v1.6.0-rc.26.md)。
- **v1.6.0-rc.25** · [多看板任务分配、重复失败暂停与额度复查](essence-thinking/references/project.md)，修复旧会话隐式写入默认板。
- **v1.6.0-rc.24** · [同目录多看板与依赖计划](essence-thinking/references/project.md)，支持侧窗切换、学习草稿隔离与工具匹配。
- **v1.6.0-rc.23** · [Wiki 依赖与定向回查](essence-thinking/references/wiki.md)、[全局和项目指令](INSTALL.md)、[网页能力清单](essence-thinking/plugins/browser-map/PLUGIN.md)。
- **v1.6.0-rc.22** · [按需独立复核](essence-thinking/references/route-review.md)与[可编辑的协作总图](studio/README.md)。
- **v1.6.0-rc.21** · [漏登记变更恢复、证据重验与历史经验复核](INSTALL.md)。
- **v1.6.0-rc.20** · [压缩后恢复、单条决定修订、项目切图与旧版收纳](INSTALL.md)。
- **v1.6.0-rc.19** · [多项目画布、SHIM 迁移、DSH 原生安装和 Codex MCP](INSTALL.md)，支持中文节点、自动避让和整理选区。
- **v1.6.0-rc.18** · [双向学习与可编辑关系图](studio/README.md)，支持自选材料、换题练习和 Markdown 笔记导出。
- **v1.6.0-rc.17** · [整包安装和同级目录复用](INSTALL.md)，下载 essence-suite.zip。
- **v1.6.0-rc.16** · [项目隔离、会话适配与协作画布](studio/README.md) 下载 essence-studio.zip 可离线使用。
- **v1.6.0-rc.15** · 按需调整观察粒度与条件，行动相同时暂存可选分支。
- **v1.6.0-rc.14** · [方法反馈](essence-thinking/references/method-feedback.md) 根据同条件的独立对照调整下次试验建议，反例可撤回建议。
- **v1.6.0-rc.13** · 完整包新增实时画布、路线复审和项目内经验候选。
- **v1.6.0-rc.9** · 修复实测发现的只读追问、局部修改与能力搜索问题。
- **v1.6.0-rc.8** · 按需探索、环境发现与最小方法组合。详见 [能力路由](essence-thinking/references/routing.md)。
- **v1.6.0-rc.7** · 七种能力按需组合、材料角色检查、最小实验与离线画布。
- **v1.6.0-rc.6** · 原生项目工具、局部变更保护、Wiki 修订、方法验证、历史索引、跨脚本自检。

- **v1.6.0-rc.4** · 项目级恢复、Wiki 决策索引、依据重验和 [Essence Watch 原生插件](essence-watch/README.md)。项目级启用见 [PowerShell 脚本](Enable-Essence.ps1)。看板依赖可选的 dsh-kanban。

- **v1.5.0** · 非阻塞 Shadow 与分层回归：shadow-runner 队列、smoke／related／full 分层回归、canary/active 只接受 full
- **v1.3–v1.4** · 证据驱动进化 / 可通读可回放限定自治（随 v1.5.0 一并发布，无独立 tag）
- [v1.2.1](https://github.com/qwertasdf123-xkw/essence-thinking/releases/tag/v1.2.1) · 任务策略编译（2026-11-15）：task-routing 契约、task-strategy 插件（9 策略）
- [v1.1.1](https://github.com/qwertasdf123-xkw/essence-thinking/releases/tag/v1.1.1) · 插件落地（2026-10-25）：P0 软约束插件四件套（context-guard / snapshot-restore / router-scan / release）
- [v1.1](https://github.com/qwertasdf123-xkw/essence-thinking/releases/tag/v1.1) · 越思考越强（2026-10-25）：元体系闭环、辩证取舍、旁路沉淀、产出协议
- [v1.0](https://github.com/qwertasdf123-xkw/essence-thinking/releases/tag/v1.0) · 无限进化，你想即所得（2026-10-21）

## 协作生态

- [dev-pipeline-dsh](https://github.com/qwertasdf123-xkw/dev-pipeline-dsh) — 11 步开发流水线，与本案互操作映射见 `references/pipeline.md` §6
- [evolutionary-architecture-skill](https://github.com/qwertasdf123-xkw/evolutionary-architecture-skill) — 演进式架构设计

## 许可

MIT
