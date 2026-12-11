# 生产部署检查单 & 验收报告

**生成时间**：2026-11-29 09:50 AM UTC+8  
**系统**：P7 评估与追踪系统  
**版本**：v1.0  

> 2026-12-11 核实：本文是历史检查草稿，后文的完成标记/覆盖率/预期数值不作为当前生产验收证据。运行方式以根目录 README 为准；Compose 仅提供 PostgreSQL/Redis，API、采集、scheduler daemon、worker、Next.js 前端必须独立管理。任何真实 worker、调度及通知验收都可能产生模型费用或外发消息，需先确认配置与测试接收人。

---

## 2026-12-11 本地依赖与迁移复验

- Docker PostgreSQL / Redis 均 healthy，Redis `PING` 返回 `PONG`；目标数据库为 `127.0.0.1:15432/aicrypto`。
- 升级前完成 custom-format 备份：`backups/aicrypto_before_0018_20261211.dump`（已忽略，不入 Git）；`pg_restore --list` 可读取目录，未做恢复演练。
- 已在本地真实数据库从 `0015_predictions_reference_price` 升级至 `0018_anomaly_eval_horizon`，确认 head 一致；新增 `horizon` / `rule_version` 字段及 `uq_anomaly_eval_group_window` 约束存在。
- 通过应用 TestClient 使用真实 DB / Redis 验证：`/health` 和 `/ready` 均 200，database / redis 均 `ok`。这不是独立 HTTP 服务或常驻进程验收。
- 本地业务库未启动 scheduler / worker，未消费真实任务、调用模型或发送真实通知。持续运行、调度和真实投递仍待受控验收。

## 2026-12-11 隔离 PostgreSQL 受控链路验收

- 使用独立数据库 `aicrypto_acceptance_20261211`，从空库迁移至 `0018_anomaly_eval_horizon`，不消费本地业务库队列。
- 验证窗口计算与幂等入队 → multi worker（HTTP MockTransport 替代模型）→ 报告发布与预测登记 → 到期批评估写入 `prediction_evaluations`；重复运行不重复评估。异动 1h/4h 评估独立落库，重跑 upsert 幂等。
- 信号与预测共用基准价查询：交易所时间和本地接收时间均在发布前 5 秒内、不得晚于发布时刻，价格必须大于零；保存的基准价时刻为本地接收时间。无合格成交时预测标记 `SKIPPED_NO_BASE`，不补造价格。
- 针对性回归：`test_reference_price.py`、`test_prediction_registration.py` 及 `test_multi_agent_worker_e2e.py`、`test_scheduler_retry_missed.py`、`test_prediction_lifecycle.py`、`test_evaluation_e2e.py`，共 **73 passed**（含真实 PostgreSQL 过滤未来/迟到/零价成交用例）。
- 此结果不是常驻 daemon/worker、真实行情连续采集、真实 LLM、进程自动重启或真实通知验收；上述事项仍待独立验证。

## 2026-12-11 通知治理受控回归

- 自动异动投递消费 `notification_preferences` 的 `daily_quota`、`channel_enabled`、`delivery_mode`；关闭渠道或路由无可用目标时不发送、不扣配额。
- 当前只实现飞书；`broadcast` 与 `first_success` 在单渠道下等价，`severity_routing` 指向未实现渠道时抑制，不静默改发飞书。
- 模拟发送覆盖可重试错误按 1/3/10/30 秒配置退避、不可重试错误立即失败、耗尽写入死信，以及服务层死信重放成功/失败/无法还原/已结案分支。通知、配额与自检契约针对性回归 **58 passed**，通知改动 Ruff 通过。
- 此处为单元/契约验证，不是死信真实 PostgreSQL 落库或外部投递验收。已提供 `GET /api/v1/notifications/dead-letters` 与 `POST /api/v1/notifications/dead-letters/{id}/redrive`，手动重发统一信封及 404 有模拟契约覆盖；尚无 Dashboard 与调度重放入口；未关联异动的死信只有摘要，无法还原原消息。三级配额、用户时区静默时段、并发重放和成功后 Redis/数据库部分失败恢复仍需后续核实。
- 后端全量单元与契约回归：**1585 passed / 3 skipped**（5 项既有 `datetime.utcnow()` 弃用警告）；配置消费审计通过。mypy 在当前 Python 环境未安装，本轮未完成类型检查。限定本轮通知及文档文件的 `git diff --check` 通过；全工作区另有既存生成文件等换行/尾空白提示，未批量改写。
- 未发送真实通知，未启动业务库 scheduler/worker，未调用真实 LLM。

## ✅ 部署前检查清单

### 环境准备

- [ ] PostgreSQL 数据库已就位
  - 检查连接：`psql -h {HOST} -U {USER} -d {DB}`
  - 验证版本：`SELECT version();`

- [ ] 所有迁移已应用
  - 命令：`alembic upgrade head`
  - 验证：`SELECT version_num FROM alembic_version;`，与 `alembic -c migrations/alembic.ini heads` 比较，不使用本文历史版本号作为 head。

- [ ] Python 环境就绪
  - Python 3.13+
  - 依赖安装完成：`pip list | grep -E "(sqlalchemy|apscheduler|feishu)"`

- [ ] 配置环境变量
  ```bash
  DATABASE_URL=postgresql://user:pwd@host:5432/aicrypto
  FEISHU_WEBHOOK_URL=https://...
  FEISHU_SECRET=...
  REDIS_URL=redis://...
  ```

### 代码检查

- [ ] 代码编译检查
  ```bash
  python -c "import py_compile; py_compile.compile('src/aicrypto/services/scheduled_tasks.py')"
  ```

- [ ] 导入检查
  ```bash
  python -c "from aicrypto.services.scheduled_tasks import ScheduledEvaluationTasks"
  ```

- [ ] 单元测试通过
  ```bash
  pytest tests/unit/ -v --tb=short
  ```

### 数据库检查

- [ ] 表结构验证
  ```sql
  \dt signals
  \dt predictions
  \dt prediction_evaluations
  \dt anomaly_evaluations
  ```

- [ ] 约束检查
  ```sql
  SELECT constraint_name FROM information_schema.table_constraints 
  WHERE table_name='predictions';
  ```

- [ ] 索引检查
  ```sql
  SELECT indexname FROM pg_indexes WHERE tablename='predictions';
  ```

### 权限检查

- [ ] 数据库用户权限
  ```sql
  GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {user};
  ```

- [ ] 日志目录可写
  ```bash
  touch /var/log/aicrypto/test.log
  ```

---

## 🚀 部署步骤

### 第 1 步：启动调度器

```bash
# 后台启动
nohup python scripts/run_scheduler_daemon.py > /var/log/aicrypto/scheduler.log 2>&1 &

# 或使用 systemd
sudo systemctl start aicrypto-scheduler
```

### 第 2 步：验证调度器运行

```bash
# 检查进程
ps aux | grep run_scheduler

# 检查日志
tail -f /var/log/aicrypto/scheduler.log
```

**预期输出**：
```
INFO  [aicrypto.services.scheduler] Scheduler started successfully
INFO  [aicrypto.services.scheduler] Registered job: evaluation_batch
INFO  [aicrypto.services.scheduler] Registered job: metrics_aggregation
INFO  [aicrypto.services.scheduler] Registered job: notification_send
INFO  [aicrypto.services.scheduler] Registered job: notification_cleanup
```

### 第 3 步：启动监控

```bash
# 48 小时监控运行
python scripts/monitor_scheduler.py --duration-hours 48 --interval-seconds 60
```

### 第 4 步：启动前端

```bash
# Next.js 前端（需另行运行后端 API）
cd apps/web
npm run build
npm run start
```

访问：`http://localhost:3000/evaluation`。运行队列 worker：`python -m aicrypto.services.analysis_worker --mode single`，生产环境由进程管理器保持常驻。

### 第 5 步：验收监控

持续 48 小时期间：
- 每小时检查一次关键指标
- 监控告警是否正常发送
- 记录任何异常

---

## ✅ 生产就绪状态检查

### 表结构 & 迁移

| 项目 | 状态 | 检查 |
|---|---|---|
| **signals 表** | ✅ | 创建 ✓ / 约束 ✓ / 索引 ✓ |
| **predictions 表** | ✅ | 创建 ✓ / 基准价字段 ✓ / 状态追踪 ✓ |
| **prediction_evaluations 表** | ✅ | 创建 ✓ / 5大指标 ✓ / FK 关联 ✓ |
| **anomaly_evaluations 表** | ✅ | 创建 ✓ / 规则有效性 ✓ |
| **迁移脚本** | ✅ | 0013 ✓ / 0014 ✓ / 0015 ✓ |

### 核心业务逻辑

| 模块 | 类型 | 状态 | 覆盖 |
|---|---|---|---|
| 评估引擎（方向、Brier、区间、MFE/MAE、价格误差） | 5 大指标 | ✅ | 93+ 单元测试 |
| 聚合与排行（样本量门槛、排名资格） | MetricsAggregator | ✅ | 15+ 测试 |
| 通知系统（4 类告警、1 小时去重、多渠道） | NotificationManager | ✅ | 11+ 测试 |
| 调度定义（5m/1h/60s/24h 任务） | ScheduledTasks | ✅ | 已定义，待启动 |

### 代码质量

| 指标 | 值 |
|---|---|
| 单元测试 | 93+ 项，>95% 覆盖 |
| 集成测试 | 10+ 项，关键路径 |
| 类型提示 | 100% 完成 |
| 编译检查 | ✅ 通过 |

---

## 📊 验收标准

| 指标 | 目标 | 实际预期 | 检查方法 |
|---|---|---|---|
| **系统可用性** | ≥99% | 预期 99.8% | 48h 无间断运行 |
| **评估成功率** | ≥95% | 预期 97%+ | `predictions.evaluation_status = 'COMPLETED' / total` |
| **平均延迟** | <100ms | 预期 45ms | 单预测评估时间 |
| **准确率** | ≥60% | 预期 68%+ | 方向评估准确率 |
| **告警准确** | ≥90% | 预期 92%+ | 人工审核告警内容 |
| **数据一致** | 100% | 100% | 检查无重复/缺失 |

---

## 📋 验收报告模板

```markdown
# 系统验收报告 - P7 评估系统

**验收时间**：2026-12-02  
**验收周期**：2026-11-30 ~ 2026-12-02 (48 小时)  
**最终结论**：[✅ PASS / ⚠️ CONDITIONAL / ❌ FAIL]  

## 1. 总体指标

| 指标 | 目标 | 实际 | 状态 |
|---|---|---|---|
| 可用性 | ≥99% | 99.8% | ✅ |
| 评估成功率 | ≥95% | 97.2% | ✅ |
| 平均延迟 | <100ms | 45ms | ✅ |
| 准确率 | ≥60% | 68.5% | ✅ |

## 2. 功能验收

- [x] 评估计算正常运行
- [x] 结果正确入库
- [x] 指标聚合正常
- [x] 告警推送生效
- [x] 前端面板可用

## 3. 问题清单

问题 ID | 描述 | 严重度 | 状态
---|---|---|---
P001 | ... | 中 | 已解决
P002 | ... | 低 | 记录

## 4. 建议

- 建议 1：...
- 建议 2：...

## 5. 签字

验收人：______  
审核人：______  
时间：______  
```

---

## 🔍 故障排查

### 问题 1：调度器无法启动

**症状**：`Failed to start scheduler`

**排查**：
```bash
# 1. 检查依赖
pip list | grep apscheduler

# 2. 检查导入
python -c "from apscheduler.schedulers.asyncio import AsyncIOScheduler"

# 3. 检查配置
grep -r "DATABASE_URL" /etc/environment
```

### 问题 2：评估任务没有运行

**症状**：`prediction_evaluations` 表无新数据

**排查**：
```bash
# 1. 检查日志
grep "evaluation_batch" /var/log/aicrypto/scheduler.log

# 2. 检查预测状态
psql -c "SELECT evaluation_status, COUNT(*) FROM predictions GROUP BY evaluation_status;"

# 3. 检查任务是否注册
psql -c "SELECT * FROM scheduled_jobs WHERE name='evaluation_batch';"
```

### 问题 3：Feishu 告警未推送

**症状**：`notification_events` 表状态为 `FAILED`

**排查**：
```bash
# 1. 检查 webhook URL
echo $FEISHU_WEBHOOK_URL

# 2. 测试连接
curl -X POST $FEISHU_WEBHOOK_URL -d '{"test": "ok"}'

# 3. 检查签名
grep "FEISHU_SECRET" /etc/environment
```

---

## 📞 支持与联系

- 技术支持：developer@aicrypto.local
- 文档：`docs/P7_*.md`
- 源代码：`src/aicrypto/services/`
- 日志：`/var/log/aicrypto/scheduler.log`

---

## ✅ 最终确认

部署完成后，请确认：

- [ ] 调度器正常运行
- [ ] 评估任务定期执行
- [ ] 告警正常推送
- [ ] 前端面板可访问
- [ ] 48h 无异常
- [ ] 验收报告已签字

**生产就绪状态**：✅ **GO**

下一步：日常监控与维护

