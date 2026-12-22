# 用 DSH 安装本质思维整包

下载 essence-suite.zip，解压到独立目录。需要 Python 3.10+ 和已初始化的本机 DSH。停止目标 profile 后安装。在解压目录运行以下命令，项目参数指向实际工作目录。默认预览，加 --apply 才执行。

~~~powershell
python studio/setup_dsh.py --profile web --root "D:/Agent Workspace/Project" --apply
dsh web
~~~

脚本内部按需调用 dsh plugin --profile web add dsh-kanban@0.2.14 和 dsh plugin --profile web add 本地生成的插件压缩包。已在 bundles 注册的看板复用。内网可追加 --kanban "D:/packages/dsh-kanban-0.2.14.tgz" 指向可信离线包，pnpm 仍可能需要缓存的依赖。服务仅适用于单人本机 profile。不要将绑定后的 profile 或生成的 tgz 分发给别人，其中含本机地址、路径及访问令牌。不要用共享网络暴露 DSH。

打开对应项目会话，右侧新标签 → 协作画布 → 流程示例。插件固定显示所选项目，Agent 工具仅供匹配的本地项目会话。每个 profile 绑定一个项目。不必改动父目录，不要求三仓、特定批次或范围配置。

## Desktop 与旧安装

RC.1 的 dsh plugin 命令拒绝 desktop。先在桌面插件管理中安装 dsh-kanban，然后将以上 --profile web 改成 --profile desktop。脚本生成本机专用 tgz 并放置项目 Skill，须通过支持本地压缩包的桌面插件管理导入该 tgz。桌面端未实测。若管理器不接受本地包，可按 studio/README.md 使用独立入口。不要同时启用旧版和整包。

手工安装 rc.16 的旧配置不会被自动覆盖。保留旧配置时，可以继续用原安装方式。要迁移，先退出宿主并备份 profile 与项目 .dsh，在 profile 的 cordis.patch.yml 仅移除旧的 essence-watch 和 essence-canvas 插入块，保留其他修改，移出手工复制的 node_modules/dsh-essence-canvas 后再安装。Web 卸载用 dsh plugin --profile web remove dsh-essence-canvas；看板独立保留。历史项目与图稿不会自动删除。

## 选配同级目录复用

~~~powershell
python shared.py "../Project" --source "../Shared" --take scripts/check.py --take docs/rules.md --apply
python shared.py "../Project"
~~~

示意路径以解压目录的相对位置为准，也可以用绝对目录。只复制指定文件和需要自行列出的依赖，副本按内容编号，新版保留旧版。只在可信工作区运行核对命令，它会按本机 manifest 路径重新读源。不要上传 .essence-imports。若启用 scope.py，在首次登记前用 --pin 指定打印的副本路径。新源有变化时先复核再决定是否换用，禁止自动改写旧项目。图稿和状态保存在各自项目内。
