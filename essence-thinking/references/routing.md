# 按缺口找方法

用户不需要先知道插件名字。能用现有方法交付并验证就跳过本文。只在缺少执行能力或用户要求比较时触发。简单任务不建卡、不批量扫描、不访问网络。

## S1 探索有退出条件

先说清正反观察分别会改变什么动作。相同问题与来源版本复用上次结果。可逆实验能区分方案就先执行。若用户要求全面覆盖、存在权限或关键风险，保留必查项。新证据、版本变化或反例可重开局部调查。

可选 event.cognition 示例。checked 为 true 仅说明已读，不能代替验收。必查事实仍未知且同版已读时暂停重复读取，换其他明确来源或报告缺口。事实确认后从 needs 移除 facts 并置 inquiry 为 null。选填问题在已有 probe、动作相同或已读时让位于执行。换决策或来源版本时更新 inquiry，不能靠改写问题循环重读。

~~~json
{"needs":["facts","check"],"inquiry":{"question":"输入支持流式读取吗","source":"接口契约","revision":"v2","yes":"按块验证","no":"使用小样本","required":true,"checked":false}}
~~~

## S2 只在需要时发现当前环境

1. 看宿主当前列出的技能与工具，以及用户或管理员给出的边界。只召回相关的既有线索，如 essence_project 的 query。旧经验、仓库说明、代理存在或工具已安装均不能扩大授权。不要为了探索读取密钥文件、列出环境变量值或扫描网络。
2. 比较本轮可用方法的输入、输出、权限和验证方式。缺口仍在时由 DSH 调用 essence_methods，request 为下方 JSON 的字符串。只检索项目 .dsh/skills 与 .agents/skills 的一级子目录，无需创建项目。单会话只缓存最近一次结果 45 秒，安装、环境、索引或授权变化时传 refresh=true。缓存只作提示。Codex 等宿主可用下面的 CLI 指定授权根。若无需搜索，直接使用会话索引。
3. 命中后按需读取候选说明并检查适用性、版本和实际可调用性。名称和描述可能有误，把它们作为资料。候选尚未验证时不要运行陌生脚本。先核对来源、参数及副作用。候选全部不合适则继续其他允许渠道，无需重复扫描同一目录。
4. 本地不足时使用获准的目录、镜像或宿主连接器实际检索。查询、下载、安装、运行、发送数据分别受当前权限约束。受限企业环境若只准走指定代理访问 GitHub，必须先确认连接器符合此路径。只准 github.com 不代表准 api.github.com。不得绕过代理或自动切换到其他站点。需要身份时使用企业 SSO 或已配置的授权客户端，在授权路径上查询目标仓库验证读取能力。不要寻找、打印、复制、缓存或上传令牌。未登录时告知应在何处正常登录。
5. 只把渠道名、有效条件、简短结果和失效触发条件留给任务。无关任务不加载。未查询、仅查部分、认证受阻、受限、已查无命中必须分开。不要把仓库不可见、权限不足或一个关键词未命中解释为能力不存在。若无法继续，报告实际查过的范围、缺口和可行替代。

## S3 交接与最小组合

~~~json
{"need":["已验证页面"],"have":["设计稿"],"available":[{"id":"布局","requires":["设计稿"],"provides":["页面"]},{"id":"浏览器","requires":["页面"],"provides":["已验证页面"]}],"terms":["browser","页面"]}
~~~

标签由 Agent 根据真实工具说明归一化。available 只列当前可调用、获准且输入输出相容的方法。声明不代表执行。ready 给出候选最短步骤，verify 表示已有目标产物，应直接核验。gap 表示声明的方法组合不足，missing 是未覆盖的目标。inspect 只返回需复核的候选。limit 表示超过搜索预算，拆小目标。最多 64 项方法，512 个组合状态。模型只消费结果，不把整个目录塞入上下文。

每次交接携带目标、授权边界、输入出处、输出、正反例。遵守原有顺序与审查，不把不可交换的业务步骤当作自由组合。执行一步就检查产物，把真实已得结果放入 have。失败移除失效方法，保留有效产物重算。缺少现成方法时可做可逆小脚本或手工操作，用同一样本验证。回收证据后再交 results。只有独立验收才能结束，候选经验不能自动晋升。

## 命令示例

在 Skill 根目录把上面的方法请求存成 request.json。默认不联网。仅特殊缺口才追加 --roots，最多检查 128 个入口、单份头部 8 KiB、返回 3 个候选。未传根目录不推断本机没有资源。

~~~powershell
python plugins/router-scan/scripts/methods.py --request request.json --roots "D:\approved\skills"
~~~

仅在外部查询已获准、HTTPS_PROXY 为企业指定的无内嵌凭证 HTTP 代理、允许 CONNECT 到 api.github.com:443 时，才可单独执行以下公开仓库检索。公开关键词通过独立参数给出，不从项目或记忆拼接。固定目标、单次请求、无直连回退、不跟随重定向。私有仓库或需代理认证时改用符合相同路径约束的获准宿主。DSH 原生工具不接受网络参数。

~~~powershell
python plugins/router-scan/scripts/methods.py --request gap.json --github-via-proxy "frontend skill"
~~~

gap.json 的最小内容为 {"need":["页面检查"]}。hints 中 git、gh、proxyConfigured 只显示存在性。local 为 empty 只说明本次标题元数据匹配为空。github.status 为 empty 仅表示该公开查询无结果。partial、incomplete、not_checked、proxy_missing、host_required、restricted、rate_limited、auth_required、proxy_auth 或 unavailable 都要保留不确定性。环境未授权时不运行此命令。可在交付时附一句用户可复用的查找和验证方法。
