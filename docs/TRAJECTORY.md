# 只在本机连接轨迹查看器

默认安装不显示外部查看器入口，不扫描系统应用、环境变量、课题或 AI 客户端的插件目录。程序不附带外部查看器、解析器、修改版、示例或用户配置。由用户自行取得并信任查看器，应用之间没有背书关系。

## 启用与停用

AILab3 与 Chalk 读取同一份本机描述文件。配置在课题、仓库和文献同步范围之外。默认没有这个文件。创建普通的 UTF-8 文本文件，保存后重启应用。停用时将文件改名为 `trajectory.json.off`，随后重启。保留应用程序和数据文件。

- Mac 路径为 `~/Library/Application Support/ResearchTools/trajectory.json`。使用自己的账户创建，不能允许其他用户改写。示例采用自装的 AIScope。

```json
{
  "version": 1,
  "label": "AIScope",
  "application": "/Applications/AIScope.app"
}
```

- Windows 路径为 `%LOCALAPPDATA%\ResearchTools\trajectory.json`。以下是路径语法示例，需要有一个能直接接收数据文件路径的本机 .exe。

```json
{
  "version": 1,
  "label": "Viewer",
  "application": "C:\\Tools\\Viewer\\Viewer.exe"
}
```

`application` 必须是本机已存在的绝对路径，Mac 选择 .app 包。可选字段 `samples` 是示例目录的绝对路径，`parser` 是本机可信辅助解析器的绝对路径。只需要打开外部程序时省略这两项。路径中不支持 ~、命令、附加参数、环境变量和网络共享。标签限 32 字符，文件上限 8 KiB。错误配置不会启动程序。

启动时只检查配置。选中轨迹并点击外部打开后，程序才将文件路径作为单独参数交给查看器。启用解析器会在预览部分格式时运行指定的本地程序，请勿采用从课题、模型回复或他人项目中复制的路径。兼容程序通过标准输出返回 JSON，需支持 `md3 FILE --frame N --cutoff R` 和 `cube FILE --max-grid N --cutoff R`。没有该解析器时仍可预览常规 XYZ 或基本 MD3。CUBE 可交给已安装的外部查看器。

AIScope（Atom Interactive Scope）由 Atsushi M. Ito 开发。请参考[上游项目](https://github.com/atsushi-m-ito/AIScope)和[许可原文](https://github.com/atsushi-m-ito/AIScope/blob/main/LICENSE.txt)。本地扩展协议由本项目维护。请独立核对修改版、额外解析器和相关组件的许可。
