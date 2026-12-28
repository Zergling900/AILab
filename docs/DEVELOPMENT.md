# 开发、构建与分发

已经收到安装包时，直接使用 [Windows](WINDOWS.md) 或 [Mac](MACOS.md) 的首次运行说明。本页的命令面向需要修改代码或自行生成应用的开发者。所有命令从仓库根目录执行。建议先在全新目录完成一次构建，确认原有开发环境没有提供未记录的依赖。

旧克隆请先核对[仓库归属与升级说明](UPGRADE.md)，不要把初代分支合到桌面工作台。

## 获取代码

可直接通过 HTTPS 克隆仓库。只想使用桌面应用时，请到[发行页](https://github.com/Zergling900/AILab/releases/latest)选择安装包。

```sh
git clone https://github.com/Zergling900/AILab.git
cd AILab
git status -sb
```

默认分支 main 提供 Mac 和 Windows 两种构建。要复现某次发布，可在全新克隆中用 `git switch --detach v0.8.1` 检出对应标签。用源码 ZIP 的开发者请解压到一个新的本机目录。仅使用已编译应用的朋友无需取得仓库权限。

### 目录速查

| 位置 | 内容 |
| --- | --- |
| `src/` | React + TypeScript 工作台、界面组件、主题、文件编辑、终端 |
| `src-tauri/` | Tauri 2、Rust 进程管理、窗口与托盘、受限的本机通信 |
| `engine/entry.py` | 本机标准输入输出服务、工作区锁、子进程入口 |
| `engine/ailab3/` | SQLite、课题、记忆、调用、文件、导入、扩展、平台适配 |
| `tests/` | Python 单元/集成测试、Vitest 组件与平台测试 |
| `scripts/` | 构建、打包、包内容校验、原生验收和可选手动探测 |
| `themes/`、`plugins/`、`docs/examples/` | 可分享的通用主题、清单和虚构数据 |
| `.github/workflows/ci.yml` | Windows 和 macOS 双平台工作流 |
| `.local/`、`out/` | 本机开发状态、下载缓存与构建结果，Git 忽略 |

## Windows 11 x64

### 安装前置工具

1. 参照[依赖清单](DEPENDENCIES.md)准备 Git、Node.js 24、CPython 3.13 x64 标准版和 WebView2 Runtime。安装 Python 时一并安装可用的启动器。`py -3.13 -V` 应输出 3.13.x。
2. 在 Visual Studio Installer 里为 Build Tools 选择「使用 C++ 的桌面开发」，确认包含 MSVC x64 工具集与近期 Windows SDK。只装 VS Code 不会提供编译器。
3. 通过 rustup 安装 Rust 的 x86_64-pc-windows-msvc 工具链，准备新的 PowerShell 窗口。尽量用本地短路径，避免深层依赖超过系统路径限制。
4. 在仓库根目录运行下列检查。已装相同版本的 pnpm 时可略过 npm 的安装命令。示例使用 `.cmd` 入口，通常无需修改 PowerShell 执行策略。

```powershell
git --version
node --version
npm.cmd install --global pnpm@11.25.0
pnpm.cmd --version
py -3.13 -V
rustup toolchain install 1.101.0-x86_64-pc-windows-msvc --profile minimal --component rustfmt
rustup override set 1.101.0-x86_64-pc-windows-msvc
rustc -Vv
```

### 安装项目依赖与运行

```powershell
py -3.13 -m venv .local\venv
$py = ".\.local\venv\Scripts\python.exe"
& $py -m pip install --require-hashes --only-binary=:all: -r requirements-windows.txt
& $py -m pip check
pnpm.cmd install --frozen-lockfile
& $py -X utf8 scripts\verify.py
```

新开 PowerShell 窗口时重新设置 `$py`。也可以直接写出该解释器的完整相对路径，无需激活脚本。若已安装标准 CPython 3.13 而没有 py 启动器，请将前两个 `py -3.13` 调用改用这个解释器，先检查 `python -V`。

```powershell
pnpm.cmd tauri dev
```

开发版使用本机 Vite（127.0.0.1:5173）和独立的 `.local/dev-data`。仅启动 `pnpm dev` 缺少原生进程桥，不能完成端到端验收。模型通道仍可能使用本机的真实账号，调试时选择「仅记笔记」。避免在开发环境设置指向真实工作区的 `AILAB3_HOME`。

### 生成并验证免安装 ZIP

在有桌面会话且已安装 WebView2 的 Windows x64 机器执行。运行时会临时打开一个使用合成工作区的测试窗口，随后关闭该测试进程。先关闭开发版可以减少混淆。

```powershell
$py = ".\.local\venv\Scripts\python.exe"
& $py -X utf8 scripts\verify.py --package --gui
Get-ChildItem .\out\windows
```

默认生成 `out/windows/AILab-0.8.1-windows-x64.zip` 和同名 `.sha256`。再次构建选择新的目录，例如在命令末尾追加 `--out out/windows-next`。脚本拒绝覆盖已有包。无交互窗口的主机可省略 `--gui`，交付前需另行完成窗口验证。

打包器编译 Tauri Release，拷贝经过核对的 Python 嵌入包和轮子，将引擎清单中的模块编译为字节码，加入示例、指南、第三方声明与逐文件清单。MSVC 默认静态链接 WebView2 加载器，完整 WebView2 Runtime 仍由系统提供。打包没有安装服务或注册表步骤。

### 同时生成安装程序

安装 [Inno Setup 6](https://jrsoftware.org/isdl.php)（至少 6.3），使用 `--package --gui --installer`。如果上一步已经生成 ZIP，可直接运行下面的命令复用它。

```powershell
& $py -X utf8 scripts\installer_windows.py out\windows\AILab-0.8.1-windows-x64.zip
```

脚本检查 ZIP 摘要、版本和内容后，使用 [安装模板](../scripts/installer.iss) 生成同目录的 `*-windows-x64-setup.exe` 和 `*-windows-x64-setup.sha256`。本地构建只生成文件。仅隔离的 GitHub 托管 Windows 测试机会自动试装和卸载。

## macOS Apple Silicon

首次安装或确认 Xcode 命令行工具。使用与依赖清单匹配的 Node、Python 和 Rust。首次使用 `xcode-select --install` 会打开系统安装界面，已安装时跳过。

```sh
xcode-select -p
xcrun swiftc --version
node --version
npm install --global pnpm@11.25.0
pnpm --version
rustup toolchain install 1.101.0 --profile minimal --component rustfmt
rustup override set 1.101.0
python3.13 -m venv .local/venv
source .local/venv/bin/activate
python3 -m pip install --require-hashes --only-binary=:all: -r requirements-build.txt
python3 -m pip check
pnpm install --frozen-lockfile
python3 scripts/verify.py
```

用 `pnpm tauri dev` 开发。发布前运行下面的完整构建。

如需本地预览，运行 `bash scripts/build-macos.sh --preview`。产物为 `src-tauri/target/release/bundle/macos/AILab Preview.app`。它使用独立的应用标识，课题和字体默认在预览版应用数据目录内的 `Workspace`，忽略正式版的 `AILAB3_HOME`。合成测试可另设绝对路径 `AILAB3_PREVIEW_HOME`。系统已有的 AI 客户端和账号仍可使用。要验证首次启动而不下载或登录，请用新的临时工作区点「先记笔记」。[客户端维护说明](CLIENTS.md)列出了安全检查。

```sh
source .local/venv/bin/activate
python3 scripts/verify.py --package
```

产物为 `src-tauri/target/release/bundle/macos/AILab.app`。流程会用 PyInstaller 生成含 Python 的引擎、用 Swift 编译 PDF 和分享页读取工具、构建桌面端、组装资源、执行本机临时签名及验证，再从应用内运行引擎验收。此构建没有 Developer ID 签名或公证。

`scripts/build-macos.sh` 和 `scripts/pack-engine.sh` 兼容开发机已有的 `.local/env`。该文件若存在，会被当作本地 shell 配置载入。新克隆无需创建它；只使用本人信任的文件。Tauri 需要本机文件事件服务。若出现 FSEventStreamStart 失败，在正常桌面开发终端重新执行，并检查目录可访问性。

如需发给另一位 Mac 用户，运行 `python3 scripts/verify.py --package --installer`。另外生成 `out/macos/AILab-0.8.1-macos-arm64.dmg` 和同名 `.sha256`。命令会只读挂载新映像，复制应用、推出映像，再检查复制后的签名与引擎。已有输出时请用 `--out out/macos-next` 等新目录。打包依赖构建环境里 CPython 和 PyInstaller 自带的许可文本。

## 环境与缓存

- `pnpm install --frozen-lockfile`、`cargo ... --locked` 和 `pip ... --require-hashes` 分别核对三个生态的依赖。修改应用版本时同步 package.json、Cargo.toml、Cargo.lock、tauri.conf.json 和引擎 `__version__`，测试会检查一致性。
- 首次联网构建后，Windows 运行时下载物保存在 `.local/windows-packages`。已经备好 pnpm 与 Cargo 缓存和已安装的 Python 依赖时，可用 `pnpm install --offline --frozen-lockfile` 和 `scripts/verify.py --offline --package` 重验。少一个缓存文件就应报错，不能关闭校验。
- 所有命令都在自己的仓库执行。`.local/dev-data` 可能含调试会话，不要把整个项目文件夹发给别人。如果生成发布包，使用全新、已核对的源码和空输出目录。

## 通过 GitHub 获取安装包

正式交付请使用 [GitHub Releases](https://github.com/Zergling900/AILab/releases)，选择需要的平台和对应校验文件。版本标签、发布权限、重试和短期构建产物的区别见[发布指南](RELEASE.md)。安装包中含编译后的客户端与字节码，仍可被分析，不应在源码或安装包中存放机密。
