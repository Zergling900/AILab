# AIScope 联动及署名

[**AIScope（Atom Interactive Scope）**](https://github.com/atsushi-m-ito/AIScope) 由 Atsushi M. Ito 开发。感谢原作者提供粒子模拟与电子结构数据的可视化工具。AILab3 的侧栏由 AILab3 独立维护，不代表原作者或所属机构的官方版本、合作或背书。

## 本版怎样使用

- [侧栏](../src/Special.tsx) 展示数据。[本地桥接](../engine/ailab3/scope.py) 能直接读取 XYZ 和部分 MD3。未安装其他程序时仍可使用基本预览。
- 若本机另装了可信的 `aiscope_fastcore`，可用它作为独立进程解析 MD3 和 CUBE。它是可选辅助工具，不能假定上游原版提供或授权了它。请确认其来源和路径。
- macOS 可按用户要求用已安装的 AIScope 打开文件，并列出本机安装目录中的示例。Windows 暂无原生程序联动。
- 本版安装包不附带 AIScope 应用、其修改版、GLIPS、`aiscope_fastcore` 或 AIScope 样例。仅为说明来源，随包附上[上游许可原文](licenses/AIScope.txt)。其范围不延伸到 AILab3 整体。

## 计划引入源码或分发修改版时

1. 对准确的上游版本和每项新增依赖分别核对授权。这里对照了 [上游 LICENSE.txt](https://github.com/atsushi-m-ito/AIScope/blob/main/LICENSE.txt) 和 3.8.5 的本机源码包。保存每个文件的原始版权头，记录上游版本、修改者和修改范围。
2. AIScope 主体使用 MIT。复制或分发软件或其实质部分时保留版权及许可声明，建议附完整 MIT 文本。若包含 GLIPS，须遵守随附的 BSD 三条款，源码与二进制各有保留声明的要求。未经书面许可，不用权利人或贡献者的名字为衍生产品背书。
3. 另查图标、样例、外部解析器、其他第三方组件及单位成果管理要求。AI 辅助修改不会取消原有声明或自动确认新代码的权属。公开前检查实际交付件，并把衍生版本与上游原版标明区分。
