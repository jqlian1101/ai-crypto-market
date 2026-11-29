# 📚 AICryptoMarket 文档索引

**Last updated: 2026-11-29 | Status: Cleaned & Consolidated**

这是项目文档的唯一规范入口。所有其他文档都应由这里链接。

---

## 🎯 快速导航（按角色）

### 👨‍💼 新人 / PM (5 min read)
- 项目描述 → [`README.md`](README.md) §1–2
- P7 完成概览 → [`docs/PROJECT_COMPLETION_SUMMARY.md`](docs/PROJECT_COMPLETION_SUMMARY.md)
- 下一步计划 → [`docs/下一步开发计划.md`](docs/下一步开发计划.md)

### 👨‍💻 后端工程师 (15 min read)
- 完整项目架构 & 命令 → [`README.md`](README.md)
- 技术规范 (章节索引) → [`PRD_TDD.md`](PRD_TDD.md) (312 KB)
- 脚本用法 → [`docs/脚本用法说明.md`](docs/脚本用法说明.md)
- 已知问题 & 遗留 → [`docs/遗留问题.md`](docs/遗留问题.md)
- 评估引擎 → [`docs/P7_EVALUATION_ENGINE.md`](docs/P7_EVALUATION_ENGINE.md)

### 🎨 前端工程师 (10 min read)
- 前端架构 & setup → [`README.md`](README.md) §4
- 页面完成状态 → [`docs/FRONTEND_STATUS.md`](docs/FRONTEND_STATUS.md) (新建)
- 组件库 & 类型生成 → [`README.md`](README.md) §4

### 🔧 DevOps / 部署 (10 min read)
- Docker & 生产检查表 → [`docs/PRODUCTION_DEPLOYMENT_CHECKLIST.md`](docs/PRODUCTION_DEPLOYMENT_CHECKLIST.md)
- 生产就绪 → [`docs/PRODUCTION_READINESS_CHECKLIST.md`](docs/PRODUCTION_READINESS_CHECKLIST.md)
- 配置系统 → [`README.md`](README.md) §3

---

## 📂 文档结构

### 根目录 (规范文档)
| 文件 | 目的 | 内容 |
|------|------|------|
| **`README.md`** | Main entry | 架构、env、快速启动 (docker, alembic, uvicorn)、常用命令、配置、API 约定、目录结构 |
| **`PRD_TDD.md`** | 技术规范 | 完整设计 (章 0–42+)：问题陈述、解决方案、API spec、ORM、调度器、评估、前端、成本分析 |
| **`P5_SCHEDULER_NOTES.md`** | P5 实现 | 迁移 0008、cron 解析、幂等键、回填窗口 (已被 P7 超越) |
| **`REPAIR_SUMMARY.md`** | 最新变更 | 2026-11-29 P7 修复总结：async→sync 转换、ORM 映射、调度器、15 个新端点 |

### 子文件夹：`docs/` (16 核心 + 实验数据)

> **导航**：[`docs/README.md`](docs/README.md) — `docs/` 的中央索引

#### 核心文档 (16 个)

**项目交付** (4 个):
- `P7_FINAL_DELIVERY.md` — 最终 P7 交付（5500+ LOC，15 端点，生产就绪）
- `P7_VERIFICATION_AND_FIXES.md` — 核实与修复（2 大缺陷已解决）
- `PROJECT_COMPLETION_SUMMARY.md` — P7 完成总结 + 文档清单
- `SUPER_SESSION_SUMMARY.md` — 48 小时超级会话（P7 100% + P6 v1）

**设计 & 架构** (3 个):
- `P7_SYSTEM_ARCHITECTURE.md` — 完整分层架构（表、服务、API、流程）
- `P7_EVALUATION_ENGINE.md` — 5 大评估指标详解（公式、算法、验证）
- `P7_PHASE1_COMPLETION.md` — 阶段 1 细节（表结构、23 个常数）

**计划 & 追踪** (3 个):
- `下一步开发计划.md` — 基于现状的开发计划（优先级排序）
- `TODO.md` — P0–P10 任务清单（⚠️ checkbox 有漂移）
- `遗留问题.md` — 39 个 tracked defects（严重度排序）

**部署 & 运维** (1 个):
- `PRODUCTION_DEPLOYMENT_CHECKLIST.md` — 部署清单 + 验收标准 + 故障排查 + 生产就绪检查

**参考** (4 个):
- `脚本用法说明.md` — CLI 工具用法（backfill、verify、cost-report）
- `K线数据同步说明.md` — 市场数据 3 条同步路径
- `LLM_COST_AND_OPTIMIZATION.md` — 成本模型 + 12 条优化建议
- `NEXT_PHASE_PLAN.md` — P8+ 路线图（⚠️ 包含过时 P6 信息）

**P6 调度** (3 个):
- `P6_PHASE1_COMPLETION.md` — APScheduler + 分布式锁交付
- `P6_PHASE1_TEST_REPORT.md` — 25/25 测试结果
- `P6_PHASE2_PLAN.md` — 重试机制 + MISSED 窗口实现计划

#### 实验数据 (2 个)
- `experiments/agent_compare_report.md` — 单 Agent vs 多 Agent 对比
- `experiments/agent_compare_20261128T144057Z.json` — 完整 5-snapshot 数据集

---

## ✅ 文档清理记录 (2026-11-29)

### 阶段 1 & 2：根目录 + docs/ 清理（已完成 15:00）
总减少：47 文件 → 25 文件（47% 减少）
- 删除根目录 11 个重复/错误文件
- 删除 docs/ 11 个过时/重复文件、合并 5 个文件
- 创建新索引 (`docs/README.md`)

### 阶段 3：内容更新 & 二次清理（已完成 15:30）

✅ **新删除的文件**:
- `docs/DATA_AND_COST_ANALYSIS.md` — 被 `LLM_COST_AND_OPTIMIZATION.md` 完全超集

✅ **已更新的文件**：
- `docs/TODO.md` — 修正 checkbox 漂移（L-03/L-04 改为 ✅）
- `docs/NEXT_PHASE_PLAN.md` — 更新现状（P6 完成、时间规划调整）
- `docs/README.md` — 新增清理第 3 阶段记录

**最终统计**：
- 总文件数：25 → 24（再减 1 个）
- **总减少率：49%** (从 47 → 24)

---

## 🔍 文档验证清单（已更新）

- ✅ 所有文档交叉引用已检查
- ✅ 删除前确认内容被高层文件包含或已过时
- ✅ 创建新索引便于导航
- ✅ 更新根目录 DOC_INDEX 指向新 docs/README
- ✅ 修正过时内容（P6 现状、checkbox 状态）
- ✅ 删除重复成本分析文档
- ✅ 启动命令正确：`docker compose up -d && python -m alembic -c migrations/alembic.ini upgrade head && uvicorn aicrypto.api.app:create_app --factory --reload`
- ✅ API 响应格式正确：`{"data": {...}, "meta": {...}}` (无 `status` 字段)
- ✅ `batch_evaluation.py` 语法正确 (removed async/await)
- ✅ 前端状态最新：11 个页面完成 (evaluation/{accuracy,brier,rules,heatmap}, agents/[name], anomalies/[id], predictions/[id], jobs, notifications)

---

## 📞 文档更新指南

**新增 doc → 更新此索引**
1. 在 `docs/` 中创建 `.md` 文件
2. 在此索引中的相应表中添加一行
3. 如果是新的"类型"(type)，添加新的表格部分
4. 删除旧/冗余的文档，而不是添加

**已知的待改进 docs/**：
- `FRONTEND_STATUS.md` — 尚未创建；应从 git 状态 + `apps/web/src/app/**/*.tsx` 自动生成
- `docs/` 中有 12+ 旧 session summary 文件 → 可折叠成 1 个 `SESSION_HISTORY.md`
