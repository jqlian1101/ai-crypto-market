# 文档导航

更新日期：2026-12-11。根目录入口见 [`DOC_INDEX.md`](../DOC_INDEX.md)。

## 当前维护文档

| 文档 | 用途 |
|---|---|
| [`README.md`](../README.md) | 环境要求、快速启动、后台进程、常用命令、目录与开发约定 |
| [`PRD_TDD.md`](../PRD_TDD.md) | 产品与技术设计、目标行为、验收标准；不等同于全部已实现 |
| [`TODO.md`](TODO.md) | 分阶段任务追踪 |
| [`遗留问题.md`](遗留问题.md) | 已知缺陷、修复记录与仍待验证的风险 |
| [`PRODUCTION_DEPLOYMENT_CHECKLIST.md`](PRODUCTION_DEPLOYMENT_CHECKLIST.md) | 运行进程、部署检查与验收要求 |
| [`脚本用法说明.md`](脚本用法说明.md) | 独立 CLI 工具与使用注意事项 |
| [`K线数据同步说明.md`](K线数据同步说明.md) | 行情同步与补数链路 |
| [`LLM_COST_AND_OPTIMIZATION.md`](LLM_COST_AND_OPTIMIZATION.md) | 模型调用成本与优化建议 |

## 设计与规划参考

以下文档包含特定阶段的设计或计划，阅读时需对照源码及当前问题清单，不应据此判断生产完成度。

- [`P7_SYSTEM_ARCHITECTURE.md`](P7_SYSTEM_ARCHITECTURE.md)：评估相关架构参考。
- [`P7_EVALUATION_ENGINE.md`](P7_EVALUATION_ENGINE.md)：评估指标与算法说明。
- [`下一步开发计划.md`](下一步开发计划.md)：阶段开发计划。
- [`NEXT_PHASE_PLAN.md`](NEXT_PHASE_PLAN.md)：后续路线图参考。

## 实验记录

- [`experiments/agent_compare_report.md`](experiments/agent_compare_report.md)：单 Agent / 多 Agent 对照报告。
- [`experiments/agent_compare_20261128T144057Z.json`](experiments/agent_compare_20261128T144057Z.json)：该次实验的数据快照。

实验记录用于复现和解释特定运行，不代表普遍性能或最新模型表现。

## 历史归档

`archive/` 保存阶段交付、测试报告和会话总结，保留溯源价值，不作为当前运维入口。

| 文档 | 历史内容 |
|---|---|
| [`REPAIR_SUMMARY.md`](archive/REPAIR_SUMMARY.md) | P7 服务与前端路由修复总结 |
| [`P6_PHASE1_COMPLETION.md`](archive/P6_PHASE1_COMPLETION.md) | P6 第一阶段交付 |
| [`P6_PHASE1_TEST_REPORT.md`](archive/P6_PHASE1_TEST_REPORT.md) | 当时的测试结果 |
| [`P6_PHASE2_PLAN.md`](archive/P6_PHASE2_PLAN.md) | P6 第二阶段计划 |
| [`P7_PHASE1_COMPLETION.md`](archive/P7_PHASE1_COMPLETION.md) | P7 第一阶段交付 |
| [`P7_FINAL_DELIVERY.md`](archive/P7_FINAL_DELIVERY.md) | P7 阶段交付总结 |
| [`P7_VERIFICATION_AND_FIXES.md`](archive/P7_VERIFICATION_AND_FIXES.md) | P7 核实与修复记录 |
| [`PROJECT_COMPLETION_SUMMARY.md`](archive/PROJECT_COMPLETION_SUMMARY.md) | 阶段完成概览 |
| [`SUPER_SESSION_SUMMARY.md`](archive/SUPER_SESSION_SUMMARY.md) | 历史开发会话总结 |

## 维护约定

- 启动与命令说明优先维护根 `README.md`；详细专题放在 `docs/`，本文件只维护导航。
- 新增、移动或删除文档时，同步修复相对链接，避免链接到尚未创建或已删除的文件。
- 不在索引重复记录文件大小、固定测试数量、完成率等容易漂移的信息。
- 阶段总结归入 `archive/`，保留上下文，不将历史“全部完成”描述作为当前验收结果。
- 文档与代码发生冲突时，记录问题并以实际行为和测试证据校正，不直接勾选未验证任务。
- 部署检查表保留验证边界和待填写项，不预填成功指标或生产就绪结论；历史验证记录须注明环境与替代外部服务的方式。
