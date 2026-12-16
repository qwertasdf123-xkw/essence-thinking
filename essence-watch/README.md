# Essence Watch 0.1.0-rc.2

面向 DeepSeek Harness 0.3.0-rc.1。与 Essence Thinking 1.6.0-rc.4 配套。已在隔离的真实 headless 宿主调用 skill 工具，手动派发回合结束事件，核对动态提示及 dsh-kanban 0.2.14 真实工具的建卡、幂等和重开。没有调用线上模型。0.3.0-rc.2 和 0.2.1-rc.5 只验证基础加载与提示。0.3.0-rc.3 对照公开接口，未实机核验。

## 使用
下载包含脚本、插件与 Skill 原目录的整个仓库或离线包，不覆盖自定义全局安装。在解压目录中打开 PowerShell。变量只对当前进程及其后代生效。示例要求 CLI 的 dsh 命令可用，否则用其完整路径。第一次用合成项目，保持插件目录位置不变。
```powershell
./Enable-Essence.ps1 -Workspace 'D:\demo' -Kanban
Set-Location $env:ESSENCE_PROJECT_ROOT
dsh web --patch $env:ESSENCE_PATCH
```
其他 profile 可替换 web。桌面应用单独从图标启动不会继承 --patch。已运行的 Desktop 不自动加载新插件。仅加载了 Skill 不能证明插件生效。Linux 或自有 profile 可将本目录 index.mjs 的绝对路径作为 Cordis 插件层加载，设置 ESSENCE_PROJECT_ROOT，需注入 agents、workingDirectory、tools、systemPrompt。不设置路径时不监听。不要同时加载同名插件。关闭时不再传入 overlay 即可，项目 Skill 单独保留在 .dsh/skills/essence-thinking。

## 看板
启用 ESSENCE_KANBAN=1 前确认允许写当前工作区卡片，需当前 profile 提供 dsh-kanban 工具。使用 board.py --event 或 --refresh 生成 Wiki 与 kanban-view.json。回合将结束时先通过 board_list 获取 ID，只管理 essence-managed 和阶段摘要双标签卡，单向投影，不修改其他卡片，不自动删除已撤销项。托管卡字段会被刷新，请在源决定中修改。检查到材料变化时保守重开托管卡，按 board.py --refresh 查看真正受影响的项。缺少工具、卡片冲突或状态版本不一致时检查 .essence/watch/ 与插件日志。项目每次只允许一个写入者。已有内容较多的项目先复核本地记录和卡片可见范围。

## 自测
Node 24.22.3，运行 node --test essence-watch/test.mjs 测试模拟回调。Skill 回归运行 python -B -m unittest discover -s tests。真实宿主另需验证部署环境的版本和权限。测试不用生产资料。

## 功能与边界
- session/event 观察用户纠错、变更、复用意图（中文关键词线索）、工具失败和 compaction/summary。agent/pre-step 检查已登记文件。systemPrompt.context 动态提供固定范围提醒，不把项目文本拼进系统提示。agent/turn-stopping 检查可能漏更新和未解决的依据变化，收取失败草案。提示可以被模型忽略，不能拦截已生成的回答，不是硬门禁。持续存在的失败可能重复提示。
- 在 .essence/watch/ 写去重信号，含时间、事件类型、会话 ID 摘要、序号、轮次、版本，未保存消息正文。无网络调用。会话摘要不等于来源族。关键词存在漏报和误报。同步散列仅适合小型本地项目，每次最多检查 100 个登记项、合计 8 MiB，project.json 上限 8 MiB。超过、不可读或丢失时返回 unknown，无法验收。使用前评估延迟和数据权限。新增但未登记的文件、未编码的业务错误无法自动识别。
- .essence/cases.jsonl 上限 4 MiB。仅将 validated-failure 转成 watch/drafts 下的待审指针，按原 case_id 摘要去重。未记录失败时不能自动发明失败事实。原理线索仅入队。不会写 active、覆盖规则或伪造回归通过。缺 source_family 时需回查真实底稿；两个分支同源，不能当成两次独立支持。
- 导出草案命令为 node drafts.mjs PROJECT rc3 watch ，把标准输出保存为 UTF-8 无 BOM 的 suite.json。给出包含测试输入、预期、禁答和独立证据的夹具后再运行真实对照。rc.3 的 shadow.py plan-regression --suite suite.json --tier related --changed-stages Explore 仅负责选题。请勿将草案视为已执行测试。
- 真机首轮先验证事件接收、项目隔离、误触发、压缩恢复和静默修改，再用同一原始状态分别启停插件盲测，保留失败和耗时。确保项目有 rc.3 的 board.py，模型能定位它。只使用合成样本。

参考 [核心事件](https://github.com/deepseek-ai/deepseek-harness/blob/d87fa15ef2c744cab21b4684eb7bd3d882c36a39/docs/subsystems/core.md)、[系统上下文](https://github.com/deepseek-ai/deepseek-harness/blob/d87fa15ef2c744cab21b4684eb7bd3d882c36a39/packages/context/working-directory-context/src/index.ts)、[会话事件](https://github.com/deepseek-ai/deepseek-harness/blob/d87fa15ef2c744cab21b4684eb7bd3d882c36a39/packages/core/session/src/index.ts)。
