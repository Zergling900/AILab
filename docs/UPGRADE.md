# 从 AILab3 升级到 AILab

从 0.8.0 起，本仓库的桌面工作台统一使用 **AILab**。版本号延续 0.7 系列。初代 Python 网页应用的 v1.0.0 属于另一条历史，不能据此比较两套程序的新旧。

## 我只用桌面应用

1. 在旧版保存草稿，等运行中的任务结束，从设置中完全退出。复制整个工作区作为备份。
2. 下载 [最新发行版](https://github.com/Zergling900/AILab/releases/latest)。Mac 保留旧版备份，打开新的 `AILab.app`。Windows 安装版用新安装程序升级，免安装版在新文件夹解压后打开 `AILab.exe`。旧的程序坞、任务栏或桌面快捷方式可能仍指向旧应用，请用新入口替换。
3. 核对自己熟悉的课题、已有消息、文件和扩展。重开一次再确认。常规升级无需导入或移动旧库。
4. 如果看到空课题，先在设置中核对实际目录和系统用户，再检查 `AILAB3_HOME`。保留两份目录并退出应用，切勿把运行中的数据库直接覆盖到另一份上。

| 用途 | 继续使用的位置或标识 |
| --- | --- |
| Mac 数据 | `~/Library/Application Support/AILab3/` |
| Windows 数据 | `%LOCALAPPDATA%\AILab3` |
| 应用、安装与 WebView 标识 | `io.github.zergling900.ailab3` |
| 自选工作区和客户端 | `AILAB3_HOME`、`AILAB3_CODEX`、`AILAB3_CLAUDE`、`AILAB3_AGY` |
| 扩展 | 插件 API 1、既有主题 ID、与 Adatom 交换的文件格式均保持不变 |

初代的 `AILab` 数据目录和 `AILAB_HOME` 可能另有用途。请勿为了匹配显示名重命名数据目录，也不要同时用两套程序打开同一份数据库。

## 我在维护 Git 克隆

GitHub 上的 [AILab](https://github.com/Zergling900/AILab) 是现行桌面工作台。初代放在 [AILab-legacy](https://github.com/Zergling900/AILab-legacy)。两个仓库的历史、分支、标签互相独立。本次未向它们导入 AILab2 的代码。

**先在每个克隆里分别确认身份，再拉取或推送。** 旧的 `Zergling900/AILab` 地址现已指向桌面工作台。只看远端地址无法识别旧克隆。

```sh
git status --short --branch
git log -1 --oneline
git remote -v
```

- 有 `src-tauri/tauri.conf.json`、`engine/ailab3/` 和桌面版本历史的克隆，对应 `git remote set-url origin git@github.com:Zergling900/AILab.git`。
- 有 `run.py`、`lab.example.toml` 和初代历史的克隆，对应 `git remote set-url origin git@github.com:Zergling900/AILab-legacy.git`。
- 使用 HTTPS 的开发者可以把上面的 `git@github.com:` 换成 `https://github.com/`。核对 `git remote -v`，再用 `git ls-remote origin refs/heads/main` 检查归属。若不确定，另开目录克隆，不要合并无关历史。

移动源码目录后，应按[构建指南](DEVELOPMENT.md)重建绑定旧路径的 Python 虚拟环境和包管理器缓存。内部 Python 模块名保留以支持现有工具。发布只从桌面仓库的主分支打新标签，历史安装包仍用当时的文件名。
