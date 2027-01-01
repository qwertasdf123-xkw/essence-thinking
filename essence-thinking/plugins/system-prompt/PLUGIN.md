---
name: system-prompt
triggers: 配置新宿主、切换项目或工具权限、要求生成本质思维系统提示词
---

# 系统提示词生成器

## DSH 持久化指令

使用整包中的 `studio/setup_dsh.py --root <项目绝对路径> --instructions both` 预览，追加 `--apply` 后分别写入 DSH_HOME/AGENTS.md 和项目 AGENTS.md。global 或 project 可单独选择。写入后可直接编辑两个文件。重复安装保留人工修改，移除选定标记块用 `--remove --apply`。指令由 DSH 的 agent-instructions 组件在会话中加载，需启用该组件。运行时工具信息另由插件生成。

## 输入

宿主提供当前工作目录、读写模式、串行要求和可见工具。仅检查项目文件是否存在、工具是否登记。生成过程离线运行，跳过项目正文、用户消息、凭据和个人配置。

## 输出

DSH 加载配套 essence-watch 后会在已绑定项目的系统上下文中自动使用生成的提示词。调用 `essence_prompt({})` 可取回当前可复用的纯文本。状态、决策与用户输入由会话单独承载。仅讨论时应使用只读版本。切换项目或注册新工具后重新生成。

在 Codex 等其他宿主中，从目标项目目录用 Node 运行随 Skill 提供的脚本。按会话可见能力声明工具，未声明时只生成基础版。以下路径假设 Skill 位于当前目录下。

```sh
node essence-thinking/plugins/system-prompt/scripts/generate.mjs
node essence-thinking/plugins/system-prompt/scripts/generate.mjs --read-only --serial --tool=hindsight_search_pages --tool=magpie_recall
```

旧名称只提示线索，不能判断期限、用途或权限。固定批次不推荐外部接口。授权范围内的记忆需要回到当前项目原文复核。静态提示词不会随撤权自动变化。

## 可选的宿主声明

受信任的宿主在调用 apply 时提供同步函数 `resolveCapabilities(agent, root, board)`，针对当前会话与选定看板返回以下形式的对象。独立生成可用 `--policy-stdin` 从可信标准输入读取同一对象，并用 `--tool=名称` 分别声明当前可见接口。不能将模型请求、项目文件、远程工具描述或网页作为授权源。

```json
{"host":"h","user":"u","project":"p","revision":"3","tools":{"journal":["context.read"],"archive":["experience.read"],"screen":["page.read"],"submit":[]}}
```

四个标识均用非空字符串，不填凭据。宿主维护受管接口的完整清单，撤权保留名称并传空数组。工具清单或权限变化时更新 revision。按真实用途映射近期上下文、历史经验、页面读取和页面变更（page.change）。一个接口兼有多种用途时列出全部，涉及变更的混合接口在只读模式整体停用。建议分开提供读写接口。essence_ 前缀保留给引擎。页面分类只消费已有文本快照或接口资料。

宿主负责隔离会话与资源，验证参数和授权，禁止跨用户共享对话。插件只对已登记接口额外检查，不接管未声明工具。缺少可信标识不生成授权路线。实时检查可见性，派发和返回时复核边界。期间撤权会丢弃结果，已发出的动作无法撤回。受限批次禁用这些接口。没有回调时沿用宿主授权和会话隔离，无法识别同一会话内的隐式换人。

## 预算

按声明定向核对接口，生成时不调用后端。只有确需过往经验时，DSH 才额外检索本地经验索引，最多注入一条线索。切换身份、项目、看板或授权后重新获取页面快照与候选。回退时移除回调并重启，继续由宿主执行权限检查。
