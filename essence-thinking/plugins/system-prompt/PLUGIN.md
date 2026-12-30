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

将输出放入宿主允许的项目指令或系统提示词。参数声明只用于生成文本。Magpie 短期、Hindsight 长期按工具别名匹配，当前批次存在 .essence-scope.json 时禁用外部记忆提示。缺口影响判断时，模型通过宿主授权的工具读取。检索结果需回到项目证据复核。

## 预算

固定工具名查找与两次文件存在性检查。每次输出一份短文本。只在明确需要过往经验时，配套 DSH 插件才额外检索本地经验索引，一次最多注入一条线索。
