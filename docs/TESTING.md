# 测试与交付验收

先完成[开发环境安装](DEVELOPMENT.md)。默认检查只用临时目录和合成数据，不传入模型密钥，不向真实模型发送测试请求。首次下载开发依赖、读取上游工具链和获取 Windows 运行时仍需要网络。请从干净的源码目录执行，勿使用真实研究数据库做测试夹具。

## 1. 最短的复现路径

| 目的 | Windows PowerShell | macOS，已激活项目虚拟环境 |
| --- | --- | --- |
| 引擎和界面测试 | `pnpm.cmd test` | `pnpm test` |
| 跨层开发检查 | `.\.local\venv\Scripts\python.exe -X utf8 scripts\verify.py` | `python3 scripts/verify.py` |
| 构建并检查可分发应用 | `.\.local\venv\Scripts\python.exe -X utf8 scripts\verify.py --package --gui` | `python3 scripts/verify.py --package` |
| 连同安装包一起生成 | 在上一行末尾加 `--installer`，需 Inno Setup 6 | 在上一行末尾加 `--installer`，会挂载并推出测试 DMG |

`verify.py` 在收到第一个失败退出码时停止，避免用旧文件冒充新结果。它使用本次启动的解释器运行引擎测试。以下单项命令中的 `python` 表示项目 CPython 3.13，可改用上述相对路径。

## 2. 逐层定位

| 测试层 | 命令 | 要守住的行为 |
| --- | --- | --- |
| Python | `python -X utf8 -B -m unittest discover -s tests -v` | 课题关系和历史、按需记忆、多人交流、调用计量、会话恢复、提议审批、主题、导入、工作区隔离 |
| 界面 | `pnpm test:ui` | 收件人、记笔记、导入预览、主题、进展、终端重连视图和平台标签 |
| 类型与资源 | `pnpm build` | TypeScript 严格检查、Vite 正式构建。不使用开发服务器验证发布版 |
| Rust | `cargo fmt --manifest-path src-tauri/Cargo.toml --check`，然后 `cargo test --locked --release --features tauri/custom-protocol --manifest-path src-tauri/Cargo.toml` | 引擎路径含空格、Unicode 与控制符，协议分行、限制过长消息、阻止界面直接发 shutdown。先构建 UI |
| 记忆增量 | `python -X utf8 scripts/check_memory.py` | 模拟三位成员，核对首次同步、更正、稳定状态与私有备忘范围。日志里的名字是模拟成员 |
| 进程集成 | `python -X utf8 scripts/check_broker.py` | 真实进程、独占锁、笔记、证据、工作区文本、XYZ、扩展、真实 PTY/ConPTY、终端重连、退出和重开 |
| 资料导入 | `python -X utf8 scripts/check_imports.py` | 合成的两页 PDF、对话 ZIP、文本与 CSV、多种导入、旧课题、重复识别和重启 |
| 主题 | `python -X utf8 scripts/check_appearance.py` | 主题样例、导入和导出、偏好持久化、重开一致性 |
| Windows 静态验收 | `python -X utf8 scripts/verify_package.py <ZIP路径>` | 版本、架构、嵌入运行时、加载器、ABI、逐文件摘要、目录边界和敏感文件筛查。不启动包内程序 |
| Windows 运行验收 | `python -X utf8 scripts/check_windows.py <ZIP路径> --gui` | 校验整包，解压到带空格与中文的临时路径，从包内启动引擎，重验进程、导入、主题；启动 WebView2，确认界面成功请求首个课题且零调用 |

macOS 默认使用 PDFKit，未另装 pypdf 时会跳过一条 Windows 专用解析测试。Windows 缺少 pypdf 属于失败。可在 macOS 独立的测试虚拟环境额外安装 `python -m pip install --require-hashes --only-binary=:all: -r requirements-windows.txt`，此时 pywinpty 会按环境标记跳过。测试其它操作系统的 Python 代码不能替代真实 Windows 的 NTFS、终端和 GUI 运行验收。

### 发布包测试的边界

- 运行 `check_windows.py` 只使用本次可信构建及其同名 `.sha256`。不要用它执行陌生人发来的程序。省略 `--gui` 时不会测试界面启动。非 Windows 主机只会在本机 CPython 3.13 中导入解压副本的可移植字节码，并测试 PDF、中文文件和重启。
- 桌面测试使用独立的 `AILAB3_HOME` 和 WebView2 数据目录，以「收到前端首次课题请求」作为启动完成判据。它无法保证每个按钮、显卡驱动、系统缩放和登录状态都正常。
- Windows 使用真实目录联接点和硬链接进行文件边界测试。macOS 保留符号链接、FIFO 和 Unix 权限测试。压缩包测试还会检查归一化之前的原始路径。
- Mac 的 `--package` 会检查临时签名及包内引擎的三组集成测试，不会自动操作用户桌面的主应用。
- 命令行模型、网页分享服务、厂商登录与真实订阅限额随外部服务变化。自动化测试用的是模拟事件、命令和响应，不能证明某一账号今天可用。

## 3. 每次给朋友更新前

使用没有历史数据的普通用户账户，或在独立测试目录里运行。推荐保留测试时用的操作系统和应用版本。每项记录「通过 / 失败 / 未测」。

- [ ] 从原始 ZIP 全部解压到带空格和中文的目录，双击程序，进入「研究手记」。没有弹出额外命令行窗口。
- [ ] 首次打开点「先记笔记」。写入和搜索中文，完全退出后重开，确认没有重复弹窗或模型调用。使用旧版已有对话的合成库时，检查成员、账号选择和历史记录不变。
- [ ] 在「工作台设置 → 连接 AI」点「检测本机」。检查已安装的工具不会被重复勾选，未安装的工具初始均不选中。多选再取消一项，核对总下载量的变化。
- [ ] 可选联网项。只安装同意下载的客户端。测试取消和单项失败，确认已完成的安装仍可识别。点「检查登录」再自行授权。已有笔记草稿时「开始对话」不能转发内容或改动收件人。
- [ ] Windows 另用没有 WebView2 的独立测试系统，确认可以拒绝打开微软官网，安装运行时后重开能看到向导。请勿在办公机卸载系统组件来测试。
- [ ] 用示例里的 Markdown 和 CSV 预览并导入。确认取消预览不写入，确认导入后能按内容找到记录。
- [ ] 在课题文件中新建 `notes/观察.md`，修改一次后能读到旧版。通过资源管理器或访达找到正确目录。
- [ ] 新建第二课题，拖动合并与分离，核对原始记录、文件夹和成员没有被覆盖。
- [ ] 打开终端，Windows 输入 `cd`，Mac 输入 `pwd`，确认是当前课题。隐藏再打开，检查输出，最后输入 `exit`。
- [ ] 导入随包的主题和扩展，切换浅深色，确认重开仍保留。检查 125% 或 150% 缩放下的菜单、输入框和退出入口。
- [ ] 保存草稿并完全退出，备份整个测试目录。将备份恢复到另一个空目录，测试记录和文件可读。不要覆盖原始库。
- [ ] 可选联网项。用本人的低成本成员发送一条无敏感信息的短消息。检查实际通道、回复、会话、用量和停止行为。多人协作或付费 API 分开确认。未登录时标为未测。

## 4. 持续集成

[Desktop tests](../.github/workflows/ci.yml) 在 `main`、`windows/**` 的代码推送、面向主分支的 Pull Request 及可用的手动触发中运行。非打包用途的纯 Markdown 提交跳过推送测试。变更随包说明、示例或内嵌主题指南仍会触发构建。

两个环境分开验收，任一失败都会显示具体失败步骤。先在 Actions 里确认 **分支和提交号**。没有 Job 时检查工作流 YAML 语法，只有 Windows 失败时先看 Python、文件系统、ConPTY 和 WebView2 的错误。历史失败属于旧提交，修复后的结果会出现在新提交下。收到通知不意味着主分支已更新。

两台构建机只读仓库，checkout 不保留凭据。测试不使用模型密钥。PR 不上传应用。Windows 托管主机从已核验的 ZIP 生成安装程序，在临时目录试装，对比每个文件，启动 WebView2，卸载并核对临时数据库仍在。Mac 验证磁盘映像、安装副本和 arm64 架构，推出映像后再检查签名、终端、导入和主题。

私有仓库的版本标签另走[发布工作流](RELEASE.md)，只有上传和发布步骤所在的任务需要写入 Releases。离线单测覆盖版本标签、拒绝公开仓库、跳过错误提交和过期产物、文件清单、上传后损坏以及保护已有草稿。CI 只能核对声明的场景，仍应按上方清单做日常体验检查。

## 5. 真实服务验证与性能回归

### 仅在主动选择真实账号时执行

日常先用应用的「仅记笔记」完成检查。以下命令不在自动测试中，会向所选厂商发送自造测试消息并占用真实订阅额度，可能在客户端留下会话。只选已经登录的通道，不要用真实资料检查。

| 可选命令 | 目的 |
| --- | --- |
| `python scripts/probe.py gpt` | 只检查一名 GPT 客户端的启动和回复。可以替换为 claude 或 gemini |
| `python scripts/cache_probe.py claude` | 分别使用初次、新会话和接续请求，观察客户端报告的输入和缓存 |
| `python scripts/live_scenario.py --handoff gpt claude` | 在临时课题测试多人主答和追问 |
| `python scripts/check_memory.py --live gemini` | 用指定客户端检查合成的记忆修订过程 |

DeepSeek 单独付费，默认测试仅用模拟响应。确认要试时请在应用内用自己的密钥和短消息操作。不要把密钥作为测试参数提交。

### 合成性能检查

Mac 还可用 `python scripts/bench.py 1000 10000` 记录按编号查找、最近 40 条、材料长度、面板请求大小和进程峰值内存。该脚本需要 Unix 的 resource 模块，两端对比使用下方的进程检查。

可在单独的临时空间运行 `python -X utf8 scripts/check_broker.py --rows 10000`。用相同机器、Python、课题大小和构建方式比较首次打开到读出首屏的时间及后续请求中位数。该命令写入的是合成资料，行数越大越占磁盘。不要把某次机器的运行时间固化为跨设备通过门槛。

报告失败时附上提交编号、运行命令、操作系统、解释器版本、期望结果、实际结果和最短合成样例。先阅读[隐私与问题报告](../SECURITY.md)。不要上传个人工作区或完整客户端记录。
