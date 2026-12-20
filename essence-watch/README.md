# Essence Watch

请使用 Release 里的 essence-dsh.zip。保留 essence-thinking、essence-watch 和 install.py 的相对位置。详见[安装与升级](../使用说明.md)。单独的插件压缩包用于更新已有完整安装，不能脱离同版本 Skill 运行项目工具。

## essence_methods

可选的只读工具，需与同版完整包一起使用。仅按需匹配项目下的 .dsh/skills 与 .agents/skills。不会创建项目或访问网络。传入 request 字符串，例如 {"need":["页面检查"],"terms":["browser"]}。切换环境或新增技能后设置 refresh=true。输出只表示候选或可组合的方法，仍需实际执行与核验。
