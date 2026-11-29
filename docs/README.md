# 📚 docs/ 文档导航

> **项目文档的规范来源**  
> Last updated: 2026-11-29 | Cleaned & organized

这是项目深度文档的中央索引。按角色、时间和优先级组织。

---

## 🎯 快速导航（按角色）

### 👨‍💼 PM / 新人 (10 min)
- 项目完成总结 → [`PROJECT_COMPLETION_SUMMARY.md`](PROJECT_COMPLETION_SUMMARY.md)
- 下一步开发计划 → [`下一步开发计划.md`](下一步开发计划.md)
- P7 交付成果 → [`P7_FINAL_DELIVERY.md`](P7_FINAL_DELIVERY.md)

### 👨‍💻 后端工程师 (20 min)
- P7 系统架构 → [`P7_SYSTEM_ARCHITECTURE.md`](P7_SYSTEM_ARCHITECTURE.md)
- P7 评估引擎详解 → [`P7_EVALUATION_ENGINE.md`](P7_EVALUATION_ENGINE.md)
- P7 阶段 1 细节 → [`P7_PHASE1_COMPLETION.md`](P7_PHASE1_COMPLETION.md)
- 长期问题追踪 → [`遗留问题.md`](遗留问题.md) (39 个 defects)
- 任务优先级 → [`TODO.md`](TODO.md)
- CLI 脚本用法 → [`脚本用法说明.md`](脚本用法说明.md)

### 🔧 DevOps / 运维 (15 min)
- 生产部署清单 → [`PRODUCTION_DEPLOYMENT_CHECKLIST.md`](PRODUCTION_DEPLOYMENT_CHECKLIST.md)
- 生产验收报告模板 → 见部署清单后半部分

### 💰 成本分析 (optional)
- LLM 成本优化 → [`LLM_COST_AND_OPTIMIZATION.md`](LLM_COST_AND_OPTIMIZATION.md)

### 🧪 评估与对照实验 (optional)
- 多 Agent 对比报告 → [`experiments/agent_compare_report.md`](experiments/agent_compare_report.md)

---

## 📂 完整文件清单

### 核心文档

| 文件 | 大小 | 修改时间 | 用途 |
|---|---|---|---|
| **项目交付** | | | |
| `PROJECT_COMPLETION_SUMMARY.md` | 11.7 KB | 11-29 09:43 | 🏆 P7 完成总结 + 文档清单 |
| `P7_FINAL_DELIVERY.md` | 9.2 KB | 11-29 08:27 | 📝 P7 最终交付（5500+ LOC，15 端点）|
| `P7_VERIFICATION_AND_FIXES.md` | 9.5 KB | 11-29 08:00 | ✅ 核实与修复（2 大缺陷已全部解决）|
| `SUPER_SESSION_SUMMARY.md` | 10.5 KB | 11-29 07:51 | 📋 48 小时超级会话总结 |
| **设计 & 架构** | | | |
| `P7_SYSTEM_ARCHITECTURE.md` | 20.7 KB | 11-29 08:26 | 🏗️ 完整分层架构（表、服务、API）|
| `P7_EVALUATION_ENGINE.md` | 10.2 KB | 11-29 07:25 | 📊 5 大评估指标详解（公式、算法）|
| `P7_PHASE1_COMPLETION.md` | 9.3 KB | 11-29 07:22 | 📌 阶段 1：表结构 + 23 个常数 |
| **计划 & 追踪** | | | |
| `下一步开发计划.md` | 25.7 KB | 11-28 19:37 | 🗺️ 基于现状的开发计划（优先级排序）|
| `TODO.md` | 37.6 KB | 11-29 15:20 | ✓ P0–P10 任务清单（✅ checkbox 已更新）|
| `遗留问题.md` | 119.1 KB | 11-28 20:34 | 🐛 39 个 tracked defects（严重度排序）|
| **部署 & 运维** | | | |
| `PRODUCTION_DEPLOYMENT_CHECKLIST.md` | 更新 | 11-29 | ✅ 部署清单 + 验收标准 + 故障排查 |
| **参考** | | | |
| `脚本用法说明.md` | 12.9 KB | 11-27 17:01 | 🛠️ CLI 工具：backfill、verify、cost-report |
| `K线数据同步说明.md` | 5.4 KB | 11-28 12:10 | 📶 市场数据 3 条同步路径 |
| `LLM_COST_AND_OPTIMIZATION.md` | 41.0 KB | 11-25 15:05 | 💰 成本模型 + 12 条优化建议 |
| ~~`DATA_AND_COST_ANALYSIS.md`~~ | 已删除 | 11-29 15:30 | 被 LLM_COST 完全超集 |
| **P6 调度** | | | |
| `P6_PHASE1_COMPLETION.md` | 8.7 KB | 11-28 17:39 | ✅ APScheduler + 分布式锁交付 |
| `P6_PHASE1_TEST_REPORT.md` | 6.5 KB | 11-28 17:54 | 📊 25/25 测试结果 |
| `P6_PHASE2_PLAN.md` | 10.6 KB | 11-28 17:58 | 📋 重试机制 + MISSED 窗口实现计划 |
| **实验数据** | | | |
| `experiments/agent_compare_report.md` | 7.7 KB | 11-28 22:47 | 📈 单 Agent vs 多 Agent 对比 |
| `experiments/agent_compare_20261128T144057Z.json` | 6.9 KB | 11-28 22:40 | 📊 完整 5-snapshot 数据集 |
| **长期计划** | | | |
| `NEXT_PHASE_PLAN.md` | 7.8 KB | 11-29 15:20 | 🚀 P5/P8 规划 + P6 现状 (✅ 已更新)|

---

## 🧹 清理记录 (2026-11-29)

### 阶段 1：根目录清理（已完成 15:00）
删除 11 个重复/错误文件（从 15 → 4 个规范文件）

### 阶段 2：docs/ 清理（已完成 15:00）
从 32 → 16 个核心文档 (50% 减少)

### 阶段 3：内容更新 & 二次清理（已完成 15:30）

✅ **已删除** (第 2 轮)：
- `DATA_AND_COST_ANALYSIS.md` — 被 `LLM_COST_AND_OPTIMIZATION.md` 完全超集

✅ **已更新**：
- `TODO.md` — 修正 checkbox 漂移：L-03/L-04 已实现，改为 ✅
- `NEXT_PHASE_PLAN.md` — 更新现状：
  - P6 通知系统标记为 ✅ 已完成（v1.0 生产就绪）
  - 移除 P6 的"待做"项
  - 时间规划：8 天 → 5-6 天
  - 行动清单：反映实际进度

**最终统计**：
- docs/ 文件数：20 → 19 (再减 1 个)
- 总减少率：**51%** (从 47 → 24)

| 删除的文件 | 理由 | 替代 |
|---|---|---|
| `SESSION_SUMMARY_20261129.md` | 被 `SUPER_SESSION_SUMMARY` 包含（20% sim） | SUPER_SESSION |
| `P7_COMPLETE.md` | 被 `P7_FINAL_DELIVERY` 包含（26% sim） | P7_FINAL_DELIVERY |
| `FINAL_P7_INTEGRATION.md` | 被 `P7_VERIFICATION_AND_FIXES` 包含（同一会话） | P7_VERIFICATION |
| `P7_PROGRESS_SUMMARY.md` | 过时快照（50% complete 不符合最新 100%） | P7_FINAL_DELIVERY |
| `P6_SCHEDULER_PHASE2_GUIDE.md` | 与 `P6_PHASE2_PLAN` 重复（39.8% sim，同一内容） | P6_PHASE2_PLAN |
| `agent_compare_20261128T142743Z.json` | 草稿运行，零 token/cost 数据 | agent_compare_20261128T144057Z |
| `agent_compare_20261128T143727Z.json` | 草稿运行，70% 相似度 | agent_compare_20261128T144057Z |
| `agent_compare_20261128T143842Z.json` | 草稿运行，70% 相似度 | agent_compare_20261128T144057Z |
| `agent_compare_20261128T143450Z.json` | 草稿运行，70% 相似度 | agent_compare_20261128T144057Z |
| `agent_compare_20261128T142954Z.json` | 草稿运行，70% 相似度 | agent_compare_20261128T144057Z |
| `PRODUCTION_READINESS_CHECKLIST.md` | 与 `PRODUCTION_DEPLOYMENT_CHECKLIST` 重复（已合并） | PRODUCTION_DEPLOYMENT |

### ✅ 已合并 (5 文件 → 目标文件)

| 源文件 | 目标文件 | 操作 |
|---|---|---|
| `PRODUCTION_READINESS_CHECKLIST.md` | `PRODUCTION_DEPLOYMENT_CHECKLIST.md` | ✅ 完成 |
| 其他 P7 草稿 | `P7_FINAL_DELIVERY.md` | 已存留 |

### ⚠️ 已识别的问题

1. **`TODO.md`** — L-80 的 checkbox 状态与实际不符（L-03/L-04 已实现但未勾选）— 建议手动更新
2. **`NEXT_PHASE_PLAN.md`** — 仍列 P6 通知系统为待做，但 `SUPER_SESSION_SUMMARY` 显示已交付 — 建议更新或归档

---

## 📊 文档统计

| 类别 | 数量 | 状态 |
|---|---|---|
| 核心文档（项目交付） | 4 | ✅ 现状 |
| 设计文档（P7 架构） | 3 | ✅ 现状 |
| 计划文档（优先级、追踪） | 3 | ⚠️ 需手动更新 |
| 部署文档 | 1 | ✅ 现状 |
| 参考文档 | 4 | ✅ 现状 |
| P6 相关 | 3 | ✅ 现状 |
| 实验数据 | 2 | ✅ 现状 |
| 长期规划 | 1 | ⚠️ 过时 |
| **总计** | **21** | **16 个核心 + 5 个实验/长期** |

---

## 🔄 文档维护指南

### 添加新文档
1. 在 `docs/` 中创建 `.md` 文件
2. **更新此 `README.md`** 的"完整文件清单"表
3. 如果文件是高优先级，也更新"快速导航"部分

### 更新现有文档
- 修改后请更新 "修改时间" 列
- 如果是实质性更新，考虑在 git commit 中说明

### 删除过时文档
1. 确认内容已被其他文件超集包含
2. 在此 `README.md` 中记录删除原因
3. 执行删除

---

## 💡 建议 / 下一步

1. **短期** (本周) ✅ 已完成
   - [x] 手动更新 `TODO.md` checkbox 状态
   - [x] 更新 `NEXT_PHASE_PLAN.md` 反映最新进度

2. **中期** (下周)
   - [ ] 验收报告完成后，将验收数据添加到 `PRODUCTION_DEPLOYMENT_CHECKLIST.md`
   - [ ] 创建 `docs/FRONTEND_STATUS.md` (前端页面完成状态) — 若前端面板完成

3. **长期**
   - [ ] 建立月度文档清理流程
   - [ ] 折叠 session summaries 到单个 `SESSION_HISTORY.md` (可选)

---

**📌 此文档是 `docs/` 的唯一导航入口。保持更新，定期清理。**
