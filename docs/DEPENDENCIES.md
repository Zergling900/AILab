# 运行环境与依赖清单

适用于 AILab 0.8.1。朋友拿到完整压缩包时读第一节即可。后续各节供从源码构建、审查依赖和升级版本时使用。

## 1. 安装包的使用条件

| 平台 | 运行时需要 | 已包含 | 适用范围 |
| --- | --- | --- | --- |
| Windows 11 x64 | 本机可写的用户目录、[Microsoft Edge WebView2 Evergreen Runtime](https://developer.microsoft.com/microsoft-edge/webview2/) | 桌面程序、CPython 3.13.17 x64、SQLite、pypdf、pywinpty、离线手册和示例 | 当前用户安装程序或便携 ZIP。未提供原生 ARM64、32 位或 MSIX 包。 |
| macOS 13+ Apple Silicon | 系统 WKWebView、PDFKit、WebKit、可写的用户目录 | DMG、桌面程序、冻结的 Python 引擎、Swift 读取工具、离线手册和示例 | 构建目标为 13.0，实际系统覆盖以[验证记录](VALIDATION.md)为准。 |

两个版本都不需要用户另配 Git、Python、Node.js、Rust、Docker、远程数据库或本机常驻 Web 服务。普通笔记、检索、导入本地文档和文件管理可离线使用。联网服务、模型账号和外部工具另计。暂未提供 Linux 桌面构建。

- Windows 可在「设置 → 应用 → 安装的应用」中查看 WebView2。系统组件以[微软分发说明](https://learn.microsoft.com/zh-cn/microsoft-edge/webview2/concepts/distribution)为准。未签名试用包应从可信来源获取，请勿关闭系统防护。
- 课题记录和文件随使用增长。给程序、工作区及其备份分别留空间。打包后的大小无需用来估算研究数据量。
- 两个平台都建议把数据放在本机普通磁盘目录。SQLite 需要可靠的文件锁。Windows 文件访问对重解析点有限制，请将云端占位文件先复制到本机普通目录。

## 2. 按需接入

| 功能 | 提供方 / 本机命令 | 凭据与限制 |
| --- | --- | --- |
| GPT | [Codex CLI](https://developers.openai.com/codex/cli/) · `codex` | 使用个人 CLI 登录。可设 `AILAB3_CODEX`。 |
| Claude | [Claude Code](https://code.claude.com/docs/en/quickstart) · `claude` | 用自己的 Claude Code 账号登录。可设 `AILAB3_CLAUDE`。 |
| Gemini | [Antigravity CLI](https://antigravity.google/docs/install/?tab=cli) · `agy` | 需要支持当前非交互参数的 agy。可设 `AILAB3_AGY`。 |
| DeepSeek | [DeepSeek API](https://api-docs.deepseek.com/zh-cn/) | 默认停用。`DEEPSEEK_API_KEY` 在本机配置，独立付费。macOS 也可用只允许本人访问的 `~/.config/ailab/deepseek.key`。 |
| 订阅额度保护 | CodexBar 命令行工具 | 可选。需支持 `usage --json`。未安装时建议保持默认关闭。工作台的调用次数和已报告 token 仍可查看。 |
| 结构预览 | 内置 XYZ / 基础 MD3 | 通过[本机扩展描述文件](TRAJECTORY.md)选择独立程序。CUBE 预览需兼容解析器。 |
| 字体 | fontdb、ttf-parser、sha2、reqwest、rfd | 默认离线，导入副本和可选下载见[字体说明](FONTS.md)。 |
| 终端 | Windows 自带 cmd 或 Mac 用户 shell | Windows 使用 ConPTY，Mac 使用 PTY。人类用户操作，具有当前系统用户权限。 |
| 主题互通 | Adatom 的 `adatom.theme.v1` 文件 | 导入本地文件即可，不要求对方安装 Adatom。 |

[连接向导](CLIENTS.md)可选下载三个官方客户端。安装包只含下载清单和校验值，不含这些客户端。内置安装使用原生文件，不依赖本机 Node.js、npm 或 Rust。版本、来源和更新检查见[下载清单](../engine/ailab3/client_packages.py)。

第三方 CLI 的模型目录、命令行参数和订阅可用性由服务提供方决定。不要把客户端登录目录复制进仓库。发现客户端后还需完成登录，选择自己能使用的型号。Windows 在原生环境寻找 .exe 及已知 npm 入口，后者需要 node.exe。不会启动 WSL，也不把提示词交给任意 .cmd 脚本。完整参数见 [providers.py](../engine/ailab3/providers.py)。

## 3. 开发机需要准备什么

| 工具 | 验收环境 / 固定版本 | 作用 |
| --- | --- | --- |
| [Git](https://git-scm.com/downloads) | 当前稳定版 | 获取源码，对比修改，不管理用户数据。 |
| [Node.js](https://nodejs.org/) | 24.x，本地验证 24.24.0 | 构建 UI、测试、图标生成。 |
| [pnpm](https://pnpm.io/installation) | 11.25.0 | 和 packageManager 一致，冻结安装。 |
| [Rust / Cargo](https://rustup.rs/) | CI 使用 1.101.0，附 rustfmt | Windows 使用 x86_64-pc-windows-msvc。Mac 使用 aarch64-apple-darwin。 |
| [CPython](https://www.python.org/downloads/) | 3.13.x，常规带 GIL 版本 | 引擎、测试、构建。Windows 的字节码与原生扩展依赖 3.13 ABI。 |
| Windows | Visual Studio 2022 Build Tools 的「使用 C++ 的桌面开发」、MSVC x64、Windows 10 或 11 SDK、WebView2 | 编译 Tauri 桌面程序。安装后重新打开 PowerShell。 |
| Windows 安装程序 | [Inno Setup](https://jrsoftware.org/isdl.php) 6.3 以上的 6.x，使用 ISCC.exe | 仅生成 Setup 时需要。使用 6.x 默认安装路径或把编译器加入 PATH。 |
| macOS | Xcode 命令行工具和 macOS SDK | Swift、Clang、codesign、lipo、ditto 和 hdiutil。请使用 Apple Silicon 原生终端。 |

平台前置条件见 [Tauri 官方安装指南](https://v2.tauri.app/start/prerequisites/)。无需另外安装全局 Tauri CLI。首次构建需要访问 npm、crates.io、Rust 发布源和 PyPI。Windows 打包还需 python.org 的嵌入式运行时及 files.pythonhosted.org 的轮子。GitHub Actions 的测试不需要仓库私密变量或模型密钥。

## 4. 应用使用的直接依赖

下表便于人工检查。实际安装以清单与锁文件为准，依赖升级时一并提交相关文件。

| 组 | 当前解析版本 | 用途 |
| --- | --- | --- |
| 界面 | react / react-dom 19.3.1、lucide-react 0.552.0 | 交互和图标 |
| 原生桥 | @tauri-apps/api 2.13.0、@tauri-apps/plugin-dialog 2.9.0 | 访问受限指令和系统选择器 |
| 终端与差异 | @xterm/xterm 6.0.0、@xterm/addon-fit 0.11.0、diff 8.0.4 | 终端、布局、审阅文本 |
| 文档 | react-markdown 10.1.0、remark-gfm 4.0.1、remark-math 6.0.0、rehype-katex 7.0.1、katex 0.16.47 | Markdown 与公式 |
| 前端构建 | @tauri-apps/cli 2.13.1、vite 7.3.8、@vitejs/plugin-react 5.2.0、typescript 5.9.3、@resvg/resvg-js 2.6.2、prettier 3.10.3 | 构建、类型、图标和格式化 |
| 类型与测试 | @types/react 19.3.4、@types/react-dom 19.3.0、vitest 4.1.12、jsdom 27.4.0、@testing-library/react 16.3.3、@testing-library/user-event 14.6.15 | 类型检查和模拟交互 |
| Rust | tauri 2.13.1、tauri-build 2.8.1、tauri-plugin-dialog 2.9.0、serde 1.0.230、serde_json 1.0.157、tokio 1.55.0 | 窗口、托盘、进程、异步消息 |
| Python 引擎 | CPython 标准库，包含 sqlite3、ssl、tomllib | 数据库、调度、导入和网络请求 |
| Windows 引擎 | pypdf 7.4.2、pywinpty 3.1.2 | 文本型 PDF 与 ConPTY |
| Mac 构建 | PyInstaller 6.22.3、pyinstaller-hooks-contrib 2026.11、altgraph 0.17.5、macholib 1.16.4、packaging 26.4、setuptools 84.2.1 | 打包内置 Python；PDF 和分享页由系统框架读取 |

### 锁文件和升级规则

- [package.json](../package.json)、[pnpm-lock.yaml](../pnpm-lock.yaml)、[pnpm-workspace.yaml](../pnpm-workspace.yaml) 记录目标与完整解析结果。用 `pnpm install --frozen-lockfile`。依赖安装脚本的许可单独审查。
- [Cargo.toml](../src-tauri/Cargo.toml) 与 [Cargo.lock](../src-tauri/Cargo.lock) 记录 Rust 的直接和间接依赖。始终用 `--locked`。图标源为 `src-tauri/icons/mark.svg`，运行 `node scripts/icon.mjs` 可生成 PNG、ICNS、ICO。
- [Windows 依赖](../requirements-windows.txt) 和 [Mac 依赖](../requirements-build.txt) 均固定版本、SHA-256 和对应平台的轮子。仅更新版本号会导致哈希校验失败。不要通过移除校验来解决。
- [Windows 打包器](../scripts/package_windows.py) 内固定 [Windows embeddable package 3.13.17 x64](https://www.python.org/downloads/release/python-31317/) 和两个轮子的地址。微软加载器由 webview2-com-sys 0.39.1 提供，MSVC 使用静态版本。GNU/LLVM 交叉构建另带经哈希核对的 WebView2Loader.dll。
- 更新 Python 次版本时同时更新开发解释器约束、嵌入包、`._pth`、pywinpty ABI、打包清单、协议测试及 CI。跨系统验证后再分发。
- 不提交 node_modules、Cargo target、下载缓存、虚拟环境或用户库。两平台随附 `Third-party notices.txt`，Windows 另见 Python 许可及轮子内的上游声明。[AIScope](AISCOPE.md) 是独立的外部程序。公开发布前需复核实际分发文件及各项许可。
