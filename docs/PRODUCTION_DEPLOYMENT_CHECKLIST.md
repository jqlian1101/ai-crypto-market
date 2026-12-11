# 生产部署检查表

更新日期：2026-12-11。运行入口与环境搭建见 [`README.md`](../README.md)，当前风险见 [`遗留问题.md`](遗留问题.md)。

本表区分已有验证记录和待执行的生产验收。不以代码存在、历史测试数量或预期性能判断“生产就绪”。真实 worker、调度及通知验收可能产生模型费用或外发消息，必须先确认配置与测试接收人。

## 已有受控验证记录

以下为此前记录的验证边界，不是本次文档整理重新执行的结果：

- **本地依赖与迁移**：Docker PostgreSQL / Redis healthy，Redis `PING` 返回 `PONG`；目标为 `127.0.0.1:15432/aicrypto`。升级前备份 `backups/aicrypto_before_0018_20261211.dump` 已验证可列出目录，未做恢复演练。从 `0015_predictions_reference_price` 升级至 `0018_anomaly_eval_horizon`，确认字段与约束存在。TestClient 的 `/health`、`/ready` 均返回 200，但不是独立 HTTP 服务验收。
- **隔离数据库链路**：使用 `aicrypto_acceptance_20261211` 从空库迁移，验证窗口计算、幂等入队、multi worker、报告发布、预测登记与批评估。模型由 HTTP MockTransport 替代；异动 1h/4h 评估重跑 upsert 幂等。基准价过滤未来、迟到及零价成交；无合格成交标记 `SKIPPED_NO_BASE`。针对性回归记录为 73 passed。
- **通知治理回归**：模拟覆盖渠道开关、日配额、路由、重试退避、死信与服务层重放，针对性回归记录为 58 passed；当时后端单元与契约回归为 1585 passed / 3 skipped。仅实现飞书；没有真实外部投递、并发重放或生产死信恢复验收。当时 mypy 未安装，未完成类型检查。
- 上述记录**未证明**持续行情采集、真实 LLM、常驻 daemon/worker、自动重启或真实通知可用。本地业务库未消费真实任务。

## 一、环境与安全

- [ ] Python >= 3.13、Node.js >= 20，按仓库依赖清单安装；前端使用 `npm ci`。
- [ ] PostgreSQL / Redis 可访问；Compose 默认宿主端口为 `15432` / `16379`。
- [ ] 根目录 `.env` 配置 `DATABASE_URL`、`REDIS_URL`、`AUTH_TOKEN`；数据库 URL 使用 `postgresql+psycopg://`。
- [ ] 前端 `apps/web/.env.local` 的 `API_PROXY_TARGET` 指向后端；密钥不写入前端或 Git。
- [ ] 备份数据库并在隔离库完成恢复演练；记录回退步骤。
- [ ] 明确模型预算、单价版本、启用渠道与测试接收人，不在生产库运行会造删数据的诊断脚本。

迁移命令（`python` 表示项目虚拟环境解释器）：

```bash
python -m alembic -c migrations/alembic.ini upgrade head
python -m alembic -c migrations/alembic.ini heads
```

- [ ] 查询 `alembic_version` 并与当前源码的 `heads` 一致，不将历史版本号作为固定目标。
- [ ] 验证应用账号的读写权限、日志目录权限和备份权限；不盲目授予额外权限。

## 二、代码与契约

```bash
python -m ruff check src tests
python -m mypy
python -m pytest tests/unit tests/contract -q
```

在 `apps/web/` 中执行：

```bash
npm run typecheck
npm run lint
npm test
npm run build
```

- [ ] 记录上述检查的实际结果，未执行的项目明确标记原因。
- [ ] 在隔离 PostgreSQL / Redis 上运行相关集成测试，不让测试读写生产库。
- [ ] 后端契约变化时先运行 `python scripts/export_openapi.py`，再在前端运行 `npm run generate:api`，检查生成差异。

## 三、进程部署

Compose **只提供 PostgreSQL 与 Redis**。以下进程需要独立启动并交由进程管理器维护：

| 进程 | 命令 |
|---|---|
| API | `python -m uvicorn aicrypto.api.app:create_app --factory --host 127.0.0.1 --port 8000` |
| K 线采集 | `python scripts/run_market_collector.py` |
| 衍生品采集 | `python scripts/run_derivatives_collector.py` |
| 调度 daemon | `python scripts/run_scheduler_daemon.py` |
| 分析 worker | `python -m aicrypto.services.analysis_worker --mode single` |
| Next.js | 在 `apps/web/` 构建后运行 `npm run start` |

- [ ] 配置工作目录、虚拟环境、环境变量、日志轮转、开机启动和异常重启。
- [ ] 明确 worker 模式；`multi` 显式启用多 Agent，可能增加费用。同一队列不随意混用模式。
- [ ] `scripts/run_scheduler.py` 只是单次 tick，不作为常驻 daemon 使用；避免重复启动调度器。
- [ ] 检查探针 `/health`、`/ready` 和业务端点鉴权；这些探针不需要 Bearer Token。
- [ ] 检查前端登录令牌保存、代理链路与主要页面。

调度数据只读观察工具（需要数据库权限，不会启动调度器）：

```bash
python scripts/monitor_scheduler.py --duration-hours 48 --interval-seconds 60
```

该工具不是完整生产监控，也不替代进程存活、行情新鲜度、队列积压和外部告警监控。

## 四、受控链路验收

- [ ] 行情连续写入且时间戳、已收盘状态与缺口符合预期；衍生品 REST 轮询和 WS 分别检查。
- [ ] 调度按配置入队，无重复注册；worker 消费后状态转换、超时和重试正确。
- [ ] 经授权进行真实模型调用，核对报告、`model_runs`、`llm_cost_records` 与 Prompt 版本。
- [ ] 同步模型单价；未定价调用不能被解释为免费。
- [ ] 预测有合格发布基准价；无基准价时跳过，不伪造结果。
- [ ] 到期评估与异动评估落库，重复执行不重复计数；前端指标与样本量口径一致。
- [ ] 经授权向测试接收人发送通知，验证渠道开关、静默时段、配额、失败与死信处理。
- [ ] 模拟进程退出、数据库/Redis 短暂断连，验证恢复与幂等性。
- [ ] 连续观察约定窗口（例如 48 小时），记录真实故障、延迟、积压与资源使用，不预填性能或准确率。

## 五、故障定位

| 现象 | 优先检查 |
|---|---|
| `/ready` 返回 503 | DB / Redis 连接、端口、凭证和容器健康状态 |
| 没有新分析 | 采集是否新鲜、daemon 是否运行、任务是否入队、worker 是否存活及模型配置 |
| 没有评估结果 | 预测状态、到期窗口、可用行情与 daemon 日志 |
| 没有通知 | 渠道开关、路由、接收配置、配额、静默时段、投递状态与死信 |
| 前端 401 | `/auth/verify` 保存的令牌与后端 `AUTH_TOKEN` 是否一致 |

不要在终端或报告中打印完整 webhook、token、secret，也不要通过临时 HTTP 请求绕过通知治理逻辑试发。

## 六、验收记录

每次部署填写实际记录，而不是复用历史成功标记：

| 项目 | 实际记录 |
|---|---|
| 源码版本、配置版本 | 待填写 |
| 环境、迁移版本、备份与恢复证据 | 待填写 |
| 检查命令与通过 / 失败 / 跳过项目 | 待填写 |
| 连续运行窗口与真实指标 | 待填写 |
| 模型费用及通知授权范围 | 待填写 |
| 遗留问题、严重度与回退条件 | 待填写 |
| 结论与验收人 | 待填写 |

所有必要检查完成并有证据后，才能给出部署结论；当前文档不预设 GO 状态。
