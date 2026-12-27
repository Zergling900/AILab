# 私有版发布与分享

[GitHub Releases](https://github.com/Zergling900/AIlab3/releases) 沿用仓库读取权限。无需开放仓库或邀请朋友成为协作者。维护者可以从 Assets 下载选定文件及校验值，经仅受邀者可见的渠道分享。没有仓库权限的朋友不能直接用私有下载链接。不要发送带个人凭据或临时登录令牌的 URL。

## 选择需要的两份文件

| 用途 | 下载应用 | 下载校验值 |
| --- | --- | --- |
| Mac，Apple 芯片 | `AILab3-X.Y.Z-macos-arm64.dmg` | `AILab3-X.Y.Z-macos-arm64.sha256` |
| Windows 11 x64，当前用户安装 | `AILab3-X.Y.Z-windows-x64-setup.exe` | `AILab3-X.Y.Z-windows-x64-setup.sha256` |
| Windows 11 x64，免安装 | `AILab3-X.Y.Z-windows-x64.zip` | `AILab3-X.Y.Z-windows-x64.sha256` |

朋友只需一行中的文件。核对校验值的操作见 [Mac](MACOS.md) 和 [Windows](WINDOWS.md)。通过可信途径单独核对摘要。SHA-256 用于确认文件是否一致，不能代替开发者签名。macOS 仅使用临时签名且未经公证，Windows 尚无发布者签名。不要关闭系统安全功能。

## 维护者如何发版

1. 确认在私有仓库中工作，在 `package.json`、`src-tauri/Cargo.toml`、`src-tauri/Cargo.lock` 的 ailab3 项、`src-tauri/tauri.conf.json` 和 `engine/ailab3/__init__.py` 同步版本。更新版本记录、依赖与必要的手册，复核[第三方声明](AISCOPE.md)。
2. 合并到 main。检查 [Desktop tests](../.github/workflows/ci.yml) 中 Windows 和 Mac 的任务，确认提交号相同且两项成功。测试说明和相关依赖见[验收指南](TESTING.md)。
3. 在干净的本地 main 上更新后打标。以下命令由当前版本生成标签。已存在的标签不要覆盖或移动。

```sh
git switch main
git pull --ff-only origin main
git status --short
git log -1 --oneline
tag="v$(node -p "require('./package.json').version")"
git tag -a "$tag" -m "AILab3 $tag"
git push origin "refs/tags/$tag"
```

4. 查看 [Private desktop release](../.github/workflows/release.yml)。成功后到 Releases 检查三个下载包和三个 SHA-256。GitHub 自动附加的两个 Source code 文件不用于直接安装。只在仓库内发布，不推送给任何联系人，不自动更新其他人的电脑。

## 发布检查与权限

- 普通推送和 PR 运行只读的原生构建。非 PR 构建的 `AILab3-windows-x64` 和 `AILab3-macos-arm64` 在 Actions 中保留 7 天。它们外层是 GitHub 包装的 ZIP，需要先解开才能得到应用和摘要。Release 附件不受这 7 天的构建产物保留期限制。
- 只有推送 `vX.Y.Z` 标签才请求发布。要求私有仓库、标签与代码版本一致、提交已在 main 历史中。确认后优先使用同一提交的 main 推送验收结果。无可复用产物时，从标签调用同一套双平台构建，任一平台失败即停止。
- 只有最后的 publish 任务使用临时 `GITHUB_TOKEN` 的 `contents: write`。按文件名白名单核对全部附件及 SHA-256，先建立草稿，再下载全部附件逐一比对。确认标签和隐私状态没有变化才转为正式版。无需把个人令牌或模型密钥放入仓库。
- 遇到临时故障可对相同标签重跑失败任务。自动流程只补交自己创建的同一提交草稿中缺少的文件。检测到内容不同或已有人工草稿时停止，不覆盖。已正式发布的版本若需修复，请更新版本号另发一个补丁版。
- 未来若决定公开，需先复核仓库历史、所有 Release、构建产物、模型配置示例、第三方组件及软件授权。改公开可能让以往的发布内容也对外可见。当前流程会跳过公开仓库的标签发布，不会替维护者更改可见性。
