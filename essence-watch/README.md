# Essence Watch

已绑定的 DSH 会话自动使用[环境提示词](../essence-thinking/plugins/system-prompt/PLUGIN.md)。用 `essence_prompt` 查看可复制文本。可选的 resolveCapabilities 回调提供当前作用域和动作。宿主负责身份、资源授权和执行隔离。未配置时只提供兼容线索。

`essence_project` 默认显示生效决定、待核事项和已登记的下游影响。按 [分项查询和片段复核](../essence-thinking/references/project.md) 读取细节，脚本若需要原始结构可指定 `view=full`。方法发现按技能描述、名称与内置中英文近义词排序，最多检查 128 个目录，返回前三个候选。


请使用 Release 里的 essence-dsh.zip。保留 essence-thinking、essence-watch 和 install.py 的相对位置。详见[安装与升级](../使用说明.md)。单独的插件压缩包用于更新已有完整安装，不能脱离同版本 Skill 运行项目工具。

## essence_methods

可选的只读工具，需与同版完整包一起使用。仅按需匹配项目下的 .dsh/skills 与 .agents/skills。不会创建项目或访问网络。传入 request 字符串，例如 {"need":["页面检查"],"terms":["browser"]}。切换环境或新增技能后设置 refresh=true。输出只表示候选或可组合的方法，仍需实际执行与核验。
