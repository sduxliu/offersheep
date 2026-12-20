# OfferSheep 文档导航

首次使用从[安装与启动](../README.md)开始。维护功能时，先查[业务代码地图](architecture/code-map/README.md)，再按目标找资料。

| 要做的事 | 从哪里开始 | 使用边界 |
| --- | --- | --- |
| 了解使用流程 | [产品手册](product-manual/README.md) · [场景](product-manual/scenario.md) | 部分截图和名称来自上游版本，当前入口以应用为准 |
| 阅读代码 | [学习路线](learn/README.md) · [业务排障](architecture/code-map/README.md) | 保留内部包名 offerpilot，公开产品名为 OfferSheep |
| 确认行为 | [当前规格](../openspec/specs/) · [Knowledge 架构](architecture/knowledge-system.md) · [架构决策](architecture/decisions/README.md) | OpenSpec 从本次整改开始覆盖增量，既有功能按[仓库协议](../AGENTS.md#4-事实源)核对 |
| 开发与验收 | [文档规范](architecture/documentation-rules.md) · [选测](architecture/test-selection.md) · [发布清单](p0-release-checklist.md) | 局部回归和发布验收分别记录 |
| 追溯变化 | [开发记录](flow/README.md) · [缺陷复盘](BUGS.md) · [归档索引](archive/README.md) | 旧计划、报告中的分支和结果仅代表当时快照 |

## 新材料放在哪里

1. 新行为在 [OpenSpec 变更目录](../openspec/changes/) 编写提案、场景、设计和任务，完成后同步规格并归档。纯文档维护直接更新原文。
2. 术语、复现、验证命令与结果放在 `docs/flow/YYYY-MM-DD-<name>/`。长期架构取舍进入 ADR，用户操作说明回到手册。
3. [旧设计](superpowers/specs/) 与 [旧计划](superpowers/plans/) 按主题查阅。历史门禁仍引用具体路径，移动前先用 `git grep` 核对脚本、测试、清单和相对链接。过期且无路径约束的验收快照归入 [verification](archive/verification/)。
