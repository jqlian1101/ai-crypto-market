# AICryptoMarket 完整 TODO List

> 状态说明：`[x]` 表示已实现**且有测试覆盖**；`[ ]` 表示未做或未验证。
> 最近一次核对（2026-11-27）：P0 / P1 / P2 / P3 主体已完成，
> 后端测试 **1113 passed / 1 skipped**
> （本地 Postgres 16 + Redis 7 跑通全部集成测试）。
> P4 已完成「Prompt 外置 + 模型调用计量 + 单价表接入 + 模型分层 +
> **超时部分结果** + **成本分析报表** + **多 Agent 拆分（LangGraph）**」。
> **2026-11-27 新增**：「依赖/配置声明未消费」的**机制化拦截**已落地
> （`dependency_audit` + CI 常规检查，见 L-30），
> 并删除 5 个零消费且无计划的依赖。
> **2026-11-27 新增**：多 Agent 拆分过程中发现并修掉 2 个真实缺陷
> （L-32 并发写库 / L-33 `agent_run_id` 恒为 NULL），
> 反向验证又抓出 3 个「测试看起来有效、实际无效」（L-34）。
> **2026-11-27 追加**：多 Agent 的**验证与测试阶段**又发现 4 个缺陷
> （L-35 档位算了没用 / L-36 `agent_run_id` 其实从未接通 /
> L-37 数据缺口被算完就丢 / 降级留痕失效），
> 并新增 **45 项**测试（模型调用层 23 + 报告转换层 20 + 端到端 2）。
> 后端测试 **1113 passed / 1 skipped**，
> 反向验证 **47/47 通过**。
> **2026-12-01 决策与核对**：
> - **LLM 成本仅记录，暂不设硬上限**（用户决定）：`LLM_DAILY_TOKEN_BUDGET` / `LLM_DAILY_COST_BUDGET_USD` 保持「只声明、不拦截」，待项目运行一段时间、有真实成本数据后再决定是否启用；
> - 代码核实更新：P7 评估三表（`signals` / `predictions` / `prediction_evaluations`，外加 `anomaly_evaluations`）已有模型与迁移 `0013`–`0015`；`retention` 清理已注册为调度任务（`scheduler_daemon.register_retention`）；`/jobs`、`/anomalies`、`/predictions`、`/agents`、`/opportunities`、评估子页已脱离占位。
>
> **2026-11-28 核对更新**：P5 调度层主体（三表、补跑、分布式锁、异动定时化、日报 DEEP）已落地；
> P6 去重 / 冷却已接入真实链路（`anomaly_runner` → `notification_dispatch` → `mark_delivered`）；
> `NOTIFY_DEDUP_TTL_SECONDS` / `NOTIFY_COOLDOWN_*` 已接线；`SCHEDULER_LOCK_MODE` 白名单已清理。
> 此前文档中"APScheduler 未使用""调度表待建""去重由调用方注入"等描述已过时，以本次为准。
>
> **遗留问题（已确认存在但未修复）单独记录在 [`docs/遗留问题.md`](遗留问题.md)**，
> 本清单只列任务级待办。
>
> **下一步执行顺序与依据见 [`docs/下一步开发计划.md`](下一步开发计划.md)**——
> 那是基于**代码实际状态**（而非本清单的勾选状态）的盘点结论，
> 含「本清单标未做、实际已实现」的更正，以及待建表清单。

## P0：工程底座（先做）

- [x] 推送本地 `main` 到远端（已与 `origin/main` 同步）
- [x] 建立 CI（`.github/workflows/ci.yml`），包含 pytest、ruff、mypy、前端 typecheck/lint/test（PRD 36.4）
- [x] 运行并修复现有测试基线
- [x] 建立 `config/catalog.toml` 与 CI 校验，确认与 `Settings` 一致（PRD 32.5）
- [x] 补齐 `tests/fixtures/anomaly/`，生成异动规则回放基线 `baseline.json`（PRD 36.5、28.2 第 10 项）
- [x] 打通集成测试环境：本地已用 `docker compose` 启动 Postgres/Redis，
      设置 `ANALYSIS_TEST_DATABASE_URL` / `ANOMALY_TEST_DATABASE_URL` 后 11 个集成测试全部执行
- [x] **推送本地提交触发 CI**（L-10）：已推送 `73fdd19..c05b2f8` 并实际跑通，
      Backend（ruff / mypy / pytest）与 Frontend（typecheck / lint / test）双 job 全绿。
      P2 代码首次在 Ubuntu + Postgres 16 + Redis 7 容器环境得到验证
- [ ] 按 PRD 36.3 必测清单，逐项映射到测试用例（已有大量单元测试，但尚未形成逐条映射表，部分不变量如补数、LLM、Freqtrade 对账仍缺测试）

## P1：行情采集层（Phase 1，M1 数据可信）

- [x] Binance WebSocket 采集器（现货与 USDⓈ-M），`market_collector.py`
- [x] WS 断线重连与恢复顺序（PRD 29.3）
- [x] 缺口三通路检测与主动补数（PRD 29.4）
- [x] 仅已收盘 K 线落库并参与计算，落库层物理隔离未收盘数据（PRD 29.5）
- [x] Spot 与 Futures 对齐（PRD 29.6）
- [x] 时间戳语义（received_at、processed_at）统一（PRD 29.8）
- [x] 写入幂等与重复推送去重（PRD 29.7）
- [x] 采集层降级矩阵落地（PRD 29.9）
- [x] 限流统一 RateLimiter 与退避（PRD 27.2）
- [x] 验收：断线补数后 K 线无缺口，重复推送不产生重复记录

## P2：衍生品与盘口数据

- [x] 采集 Open Interest 并写入 `open_interest_history`（REST 轮询，60s，`derivatives_collector.py`）
- [x] 采集 Funding Rate 并写入 `funding_history`（REST 轮询，`MARKET_FUNDING_POLL_SECONDS`）
- [x] 采集盘口快照（top20 + 低频）写入 `orderbook_snapshots`，并控制磁盘占用（PRD 17、27.3）
- [x] 采集成交流写入 `market_trades`（WS `aggTrade`）
- [x] 快照构建接入衍生品与盘口数据，移除 `data_quality="DEGRADED"` 的临时标记（`analysis_worker.py`）
- [x] 补齐 Derivatives、Liquidity 所需的特征计算（`domain/market/derivatives.py`）
- [x] 真实 API 与真实库端到端验证：9 项 REST 解析、spot WS 实时消息解析、
      四张表落库、幂等语义、迁移漂移（详见 `docs/遗留问题.md` 附录）
- [x] 修复真库验证暴露的 4 个缺陷：`rowcount` 误判、`as_of` 水位线缺失（前视偏差）、
      陈旧年龄负数、基差缺失原因不精确
- [x] **SPOT 市场分流**（L-01）：新增 `MARKET_CAPABILITIES` 能力表 + `supports()`，
      client 层 `_get_supported()` 在发请求前拦截并抛 `UnsupportedMarketError`，
      collector 按能力不排期衍生品轮询、现货不订阅 `markPrice` 流。
      实测现货请求数从 4 降到 1（只剩盘口深度）
- [x] **资金费率陈旧判定落地**（L-02）：按 PRD 29.4.3 实现两条判定——
      `_check_funding_history_staleness()`（REST，阈值 8h）与
      `_check_funding_current_staleness()`（WS markPrice，阈值 2min），
      `detected_by` 区分 `REST` / `WS`
- [x] **数据保留与清理**（L-03、L-04）：已接入生产，`MARKET_TRADE_RETENTION_DAYS`、
      `RETENTION_ENABLED` 配置已消费；数据清理定时化完成
- [x] **接入真实价格变化率**（L-06）：新增 `market.price_change_pct()`，
      快照的 `detected` 改用领域层 `price_oi_divergence()` 真实计算，
      `long_short_skew()` 不再恒传 `None`。
      价格与 OI 同源（期货侧）同窗口（1h），按根数取 K 线避免边界丢数
- [x] 数据保留与清理已接入调度（`scheduler_daemon.register_retention` → `services/retention.py`，集成测试 `tests/integration/test_retention.py`）
- [ ] **futures WS 实盘验证**（L-08）：本机 `fstream.binance.com` 连得上但收不到消息，
      `markPrice` 流与 futures `aggTrade` 落库路径未跑通；需换网络环境补验
- [ ] 第二数据源交叉校验：OI / Funding / 盘口目前只有 Binance 单源（PRD 28.2 第 8 项）
- [x] 接入 P3 衍生品异动规则：`DER_OI_SURGE` / `DER_OI_FLUSH` / `DER_FUNDING_EXTREME` /
      `DER_FUNDING_FLIP` / `DER_BASIS_EXTREME` / `DER_LS_SKEW` / `DER_PRICE_OI_DIVERGENCE`
      （见 P3 章节与 L-07）

## P3：异动检测（Phase 2.5）

- [ ] 核对 PRD 22.2 约 40 条规则，补齐 MVP 要求的价格、成交量、衍生品核心规则
- [x] **异动规则配置链路**（L-07）：新增 `config/anomaly_rules.py`，
      `config/base.toml` 的 `[anomaly.rules.*]` 各段**首次被真正读取**
      （此前改配置不改变行为）。类型错误必须报错，不静默回落 0
- [x] **衍生品类规则族**（L-07）：新增 `domain/anomaly/derivatives_rules.py`，
      实现 PRD 22.2.4 的 8 条 `DER_*` 规则；
      引擎新增 `DerivativesInputs`，`anomaly_scan` 新增 `load_derivatives_inputs()`。
      **缺失数据一律 skipped，绝不当作 0**
- [x] `DER_FUNDING_EXTREME` 的 WS 预估费率通道（L-05）：
      新增 `services/funding_current.py`，采集器把 `markPrice` 的当前预估费率
      写入 Redis（键 `market:funding_current:{market_type}:{symbol}`，
      TTL 360s > 陈旧阈值 120s），异动引擎可读取。
      **不写 `funding_history`**——已结算事实不可改写；
      键缺失 = 数据缺失（标记 skipped），不得当作费率为 0
- [x] `DER_LS_SKEW` / `DER_PRICE_OI_DIVERGENCE` 的规则实现（L-07）：
      多空比用「资金费率符号 + OI 变化」的联合标量做保守推断
      （Binance `globalLongShortAccountRatio` 未采集，不可直接观测）
- [x] 显式禁用依赖 1m 的规则，并在配置中留痕
      （`base.toml` 的 `disabled_rules` 现已被读取并生效）
- [x] **取数层静默失效修复**（2026-11-25 二次验证）：4 个「规则永不触发」的缺陷
      ——基差分位取错样本（用最旧样本当当前值）、多空分位历史样本套用当前 OI 变化、
      OI 变化率单位不匹配（小数 vs 百分数）、阈值配置在调用方忘记传参时回落到硬编码默认值。
      新增 `tests/integration/test_derivatives_anomaly_inputs.py`（10 项），
      每项都经「回退修复 → 确认测试失败」验证有效性。
      **教训：读历史序列算分位/变化率的逻辑必须有端到端造数验证兜底**
- [ ] 异动阈值用 2–4 周历史数据回放校准（PRD 28.2 第 4 项）
- [ ] 每条规则的历史触发频率与后续方向性统计（PRD 28.2 第 5 项）
- [ ] 异动后表现评估与规则版本化、降权机制（PRD 17）

## P4：LLM 与 AI 分析（Phase 3，M2）

**成本分析（仅记录与分析，暂不做成本优化）**
- [x] 实现 `llm_cost_records` 写入：模型、Agent、输入输出 token、估算费用、耗时
      ——`analysis_worker.py` 在**收到响应的当下**捕获用量并落库；
      失败调用同样记录（失败也消耗 token，漏记会让成本系统性低估）。
      单价缺失时 `estimated_cost_usd` 记 0 且 `price_snapshot.priced=false`
      **显式标记「未定价」**，绝不静默按 0 计费。
      回归测试：`tests/integration/test_llm_metering.py`（7 项，真库）
- [x] 建立 `model_pricing` 单价表，记录 `pricing_version`
      ——新增迁移 `0006_model_pricing`；单价主键为 `(model_id, pricing_version)`，
      改价新增版本行而非原地覆盖。
      **发现并接入**：``base.toml`` 的 ``[llm.model_pricing]`` 段**早已存在**
      （claude-haiku / sonnet / opus 真实单价）却**从未被任何代码读取**——
      与 L-03 同源的「声明未消费」。现已由 `config/model_pricing.py` 读取，
      经 `scripts/sync_model_pricing.py` 同步进表（幂等；同版本号下单价变了
      必须报错并递增版本号）。
      回归测试：`tests/unit/test_model_pricing_config.py`（17 项）
      + `tests/integration/test_model_pricing_sync.py`（9 项，真库）
- [x] 校验单次输入 token 上限 `LLM_MAX_INPUT_TOKENS`（计量校验，非预算控制）
      ——新增 `services/llm_retry.py` 的护栏；**发请求前**用
      「请求体字符数 / 4」粗估并拦截，超限抛 `LLM_BUDGET_EXCEEDED`。
      事前拦截是必须的：输入阶梯计价（>100K 时单价 ×5，成本优化 O11），
      等模型回包才知道就晚了——钱已经花了。
      回归测试：`tests/unit/test_llm_retry.py` + `tests/integration/test_llm_retry.py`
- [x] 写入 `llm_daily_cost_usd` 指标数据，仅用于观测
      ——**发现并接入**：6 个 LLM 指标（`llm_requests_total` /
      `llm_latency_ms` / `llm_tokens_total` / `llm_cost_usd_total` /
      `llm_daily_cost_usd` / `llm_schema_invalid_total`）**定义了却无人写入**，
      与 L-03 同源的「声明未消费」。现由 `record_model_run` 统一发布。
      指标写失败**绝不影响分析任务**——观测通道不能影响业务通道。
      回归测试：`tests/integration/test_llm_metrics.py`（4 项，真库）
- [x] 成本分析报表：按模型、Agent、Prompt 版本聚合 token 与费用
      ——**数据源已就绪**（`model_runs` / `llm_cost_records` 已有真实数据），
      但**长期没有任何东西读它**——又一个「有表无读方」（L-30 那一族）。
      现新增 `services/cost_report.py` + `scripts/report_llm_costs.py`。
      **核心纪律：未定价 ≠ 免费**——
      `estimated_cost_usd` 是 NOT NULL，单价缺失时只能写 0，
      直接 `SUM` 会把「没登记单价」读成「不花钱」，成本**系统性低估**
      （与 L-05「键缺失 ≠ 费率为 0」同源）。
      因此费用**只**累加 `price_snapshot->'priced' == true` 的行；
      未定价行单独计数并报告其 token 与涉及模型；
      存在未定价调用时明确声明**总额是下界**，不是实际支出。
      分组维度：模型 / 档位 / Agent / Prompt 版本 / 调用状态 / 按日。
      `prompt_version` 与 `status` 需从 `model_runs` **LEFT JOIN** 取
      （成本表没这两列）；用 LEFT JOIN 而非 INNER JOIN——
      孤儿成本行被 INNER JOIN 抹掉会让费用**凭空减少**，而读者看不出少了东西。
      回归测试：`tests/unit/test_cost_report.py`（29 项）
      + `tests/integration/test_cost_report.py`（8 项，真库）

**重试与修复**
- [x] 实现 `LLM_MAX_RETRIES` 重试循环（退避，仅对可重试错误）
      ——新增 `services/llm_retry.py`；`retry_count` 不再恒为 0。
      **只重试可重试错误**：429 / 5xx / 传输层错误可重试，
      4xx 与 Schema 失败**不重试**（重试只是白烧钱）。
      退避为指数退避（1s→2s→4s，封顶 30s），
      且**必须落在 `LLM_ANALYSIS_TOTAL_BUDGET_SECONDS` 之内**——
      总预算不够覆盖退避时直接放弃，否则一个卡住的任务会吃光 worker 预算。
      **每一次实际发出的请求都写一行 `model_runs` + 一条 `llm_cost_records`**
      （失败尝试同样消耗 token，漏记会让成本系统性低估）。
      回归测试：`tests/unit/test_llm_retry.py`（46 项）
      + `tests/integration/test_llm_retry.py`（14 项，真库）
      + 真实 HTTP 端到端验证（16/16）
- [x] 实现 `LLM_SCHEMA_REPAIR_ATTEMPTS`：校验失败时将错误回灌模型修复一次
      ——**只回灌「模型上一次的输出 + 错误摘要」，不重传原始快照上下文**
      （PRD v2.3 / 成本优化 O12）：重传快照会让每次 Schema 失败的成本
      翻倍以上，且模型可能「重新分析一遍」给出不同结论，破坏可复现性。
      提示词明确要求「只修正，不要重新分析、不要改变已有结论」。
- [x] 修复仍失败时标记该 Agent 缺失，禁止伪造输出（PRD 32.4）
      ——新增 `record_missing_agent`：写 `agent_runs`
      （`status=FAILED`、`degraded=true`、`degraded_reason` 说明原因），
      **不写 `agent_outputs`**——没有输出就没有输出行，
      不能塞占位空对象假装有输出。一个编出来的输出会被当成真实结论
      进入汇总、报告与预测追踪，后面所有环节都无法再区分它是编的。

**Prompt 与版本**
- [x] 将 Prompt 从 `analysis_worker.py` 外置到 `prompts/<agent>/<template>.v<n}.md`
      ——新增 `config/prompts.py` 加载器；版本号从**文件名**解析
      （不写在内容里，避免「改了内容忘了改版本号」的漂移）；
      哈希基于**原始字节**；缺占位符**必须报错**，绝不让 `{schema}` 字面量发给模型；
      指定版本不存在时**报错**，不回落「最大版本」（静默回落会让「v2 不存在」
      变成「用 v1 跑」，与 L-07a 同类）。
      回归测试：`tests/unit/test_prompt_loading.py`（23 项）
- [x] 写入 `prompt_versions`（版本、哈希、变更说明）
      ——`template_hash` 与磁盘文件实际哈希一致，登记幂等（重复调用不触发唯一约束冲突）
      ——**二次验证修复 L-23**：主键补上 `template_name`
      （`analysis.v1.md` 与 `analysis.user.v1.md` 都是 `(master, v1)`，
      二元组主键会让 **user 模板的登记被静默丢弃**——
      而它承载了「快照怎么渲染给模型」的全部指令，
      PRD 24.5 的「改一个字的 Prompt 无法追溯」对它完全失效）。
      新增迁移 `0007_prompt_versions_template_name`（主键改三元组）。
      回归测试：`tests/integration/test_llm_metering.py` 新增
      `test_both_prompt_templates_are_registered`
      + `tests/integration/test_llm_retry_concurrency.py` 新增
      `test_concurrent_retry_does_not_duplicate_prompt_versions`
      + `tests/integration/test_prompt_versions_backfill.py`（3 项，新增）
      + 真实 HTTP 端到端 10/10（两个模板哈希与磁盘逐一比对一致）
      + 迁移 up/down/全新库 全链可逆
      ——**二次验证再修复 1 个缺陷**：回填漏剥 `.j2` 后缀，
      会回填出 `analysis.v1.j2` 这种**带版本号的模板名**，
      主键语义直接错了（同模板的 v1/v2 会被当成两个模板）。
      PRD 24.5 明确允许 `.j2`（或 `.md`）两种形态。
      **回填分支只在「表里已有数据」时才走到**——
      全新库迁移正常**不代表**迁移正确。
      为此把回填表达式**提取成迁移模块的公开常量**，
      测试**直接引用实现**而非抄 SQL 副本。
- [x] 输出携带 `model_id`、`prompt_version`、`agent_version`
      ——`analysis_reports.versions` 不再是 `{}`，现写入
      `model_id` / `prompt_version` / `feature_version`。
      **2026-11-27**：`agent_version` 已由多 Agent 路径写入
      （`agent_runs.agent_version`），报告 `versions` 另加 `agent_mode` 标记路径

**多 Agent 编排（PRD 4.7、24.4）**
- [x] 拆分 Technical、Market Structure、Market Regime、Derivatives、Liquidity、Event/Risk 等 Agent
      ——新增 `services/agent_registry.py` 作为**唯一真源**
      （职责边界 / 快照视图 / 证据来源域）；
      6 份子 Agent Prompt 落在 `prompts/<agent>/analysis.v1.md`
- [x] 并行 fan-out，Agent 之间互不可见
      ——`services/multi_agent.py` 用 `Send` 的**局部 state** 实现，
      **结构上就传不到**别的分支的结论，不是靠约定；
      测试断言「精确的键集合」（弱断言恒真、锁不住缺陷）
- [x] Evidence Aggregator 合并证据并标注冲突
      ——`detect_conflicts()` 只把**明确相反**的方向判为冲突；
      `UP` vs `FLAT`（证据不足）**不算**，
      否则 6 个 Agent 里一个方向明确、一个保守就会产出一堆假分歧
- [x] Master Agent 综合，区分事实、推断与待验证假设
      ——`prompts/master/synthesis.v1.md` 要求 `【事实】``【推断】``【假设】`
      三类标注；`services/multi_agent_report.py` 在转成报告时**原样保留**
- [x] 基于 `langgraph` 编排
      ——`langgraph 1.2.22`，`StateGraph` / `Send` / `Annotated + operator.add` reducer。
      **`pyproject.toml` 的声明已同步为 `langgraph>=1.2`**（原先是 `>=0.2`，
      与实际版本严重不符）；
      **白名单条目已删除**（CI 已确认它被消费）
- [x] 每次 Agent 调用写 `agent_runs` 与 `agent_outputs`，记录输入快照引用、耗时、token
      ——新增 `services/agent_persistence.py`；`agent_runs` 改为**两阶段写入**
      （`RUNNING` → 终态），先 flush 拿到 `run_id`；
      `model_runs.agent_run_id`（此前**恒为 NULL**）由此接上；
      **失败只写 `agent_runs`，绝不写伪造的 `agent_outputs`**（PRD 32.4）
- [ ] Reflection：最多 1 轮，仅针对具体争议点
      ——编排骨架已支持（冲突已识别并传给 Master），
      但**反思调用本身**未实现。
      当前由 Master 在单轮内自行处理分歧。
      **有意为之**：PRD 4.7.3「不以增加调用次数作为功能完成标准」，
      先测出单轮多 Agent 的真实成本再决定 Reflection 是否值得
- [ ] 规则基线、单模型、多 Agent 的配对对照实验（PRD 4.7.3）
      ——两条路径都已就绪（`process_one` / `process_one_multi`），
      但**尚未跑过真实对比**；需要真实快照与模型调用数据

**模型分层（PRD 24.1、24.3）**
- [x] 启用 `TIER_LIGHT` 与 `TIER_DEEP` 调用路径（当前只用 STANDARD）
      ——新增 `services/tier_routing.py`；此前 `LLM_TIER_LIGHT_MODEL` /
      `LLM_TIER_DEEP_MODEL` **定义了却无人读取**，调用路径硬编码
      `TIER_STANDARD`。现按档位解析模型，并把**实际生效**的档位写入
      `llm_cost_records.tier`（成本报表按档位分组的唯一依据）。
      **DEEP 绝不降级到 LIGHT**（PRD 24.1「不要降级这一档」）——
      拿 LIGHT 档的模型冒充 DEEP 的结果比直接失败更糟。
      回归测试：`tests/unit/test_tier_routing.py`（29 项）
      + `tests/integration/test_tier_routing.py`（9 项，真库）
      + 真实 HTTP 端到端验证（21/21）
- [x] 日报与分歧复盘使用 DEEP
      ——`tier_for_trigger()`：`RETROSPECTIVE` / `DAILY` / `WEEKLY` /
      `REVIEW` / `DEEP` 走 DEEP，其余（`MANUAL` / `SCHEDULED` / `ANOMALY`）
      走 STANDARD。**显式的 `retrospective=True` 优先于从 trigger 猜**——
      显式意图比字符串匹配可靠。
- [x] 本地模型不可用时回退云端，并在输出中标注
      ——本地传输层错误时回退云端**一次**（再回退也没用）；
      降级写入 `degraded` / `degraded_reason`（原因区分
      `LOCAL_UNAVAILABLE` 与 `TIER_MODEL_UNCONFIGURED`）。
      **静默降级最危险**——读者会以为拿到的是原档位的结论。
      云端未配置时**不做回退**（只会把「本地连不上」换成「云端也连不上」）。
- [x] 超时时输出「已完成部分」的部分结果，而非整体失败（PRD 24.4）
      ——新增 `services/partial_result.py`：从**已算好的快照**里提取
      确定性事实（各周期 regime / 结构 / 支撑阻力位），
      产出 `status="PARTIAL"` + `degraded=True` 的报告。
      **不伪造红线**（PRD 32.4）：`market_bias="UNAVAILABLE"`（**不是 `NEUTRAL`**）、
      `scenarios=[]`、`scenario_probabilities=None`、`dominant_factors=[]`。
      **Schema 修复失败是例外**——那时模型跑完了只是输出不合法，
      拿不合规输出拼部分报告等于把不可信内容洗成「部分可信」，
      故仍落 `FAILED` 并如实登记 `record_missing_agent`。
      回归测试：`tests/unit/test_partial_result.py`（18 项）
      + `tests/integration/test_partial_result.py`（4 项，真库）
      + 真实 socket 端到端 `scripts/verify_partial_result_timeout.py`
- [x] **计量独立于报告事务**（2026-11-25，L-24）
      ——**计量与报告同事务**会让模型调用失败时的**整个事务回滚**，
      **已烧掉的 token 与费用一起被销毁**，成本报表**系统性低估**
      （且模型越不稳定低估越多）。改为计量走独立事务，
      **每一次 HTTP 尝试立即提交**。
      代价：可能出现「有调用记录但没报告」——但那**恰恰是真实发生过的事**，
      比悄悄抹掉更诚实。
      回归测试：`tests/integration/test_partial_result.py::test_metering_survives_transaction_rollback`
      （让异常穿过真实 `session_scope`，断言 2 次尝试的计量存活）
- [x] **超时必须如实标为 `TIMEOUT`**（2026-11-25，L-25）
      ——超时被包成 `AICryptoError` 后**类型检查失配**，
      `degraded_reason` 会写成 `MODEL_CALL_FAILED`，
      **降级原因与真实原因不符**，排查会被引向错误方向。
      改为**同时按异常类型与错误码判定**。
      回归测试：`tests/integration/test_partial_result.py::test_timeout_is_classified_as_timeout_not_call_failure`
- [x] 报告写入 `degraded`、`degraded_reason`
      ——`create_report` 新增 `degraded_reason` 参数；
      降级时报告标记 degraded 并附原因。
      注意：`model_runs` 表**没有** `tier` 列——按档位分组是成本报表的需求，
      档位落在 `llm_cost_records.tier`（通过 `model_run_id` 关联）。

**证据与校验（PRD 4.7.3）**
> **2026-11-25 盘点更正**：以下 4 项此前标为未做，
> 但**代码里早已实现**——TODO 与实现脱节了（记为 L-26）。
> 教训：**清单是给人看的，代码才是事实**。
> 更新状态前必须 grep 实现，不能凭印象改。
- [x] 程序校验 `source_path` 指向的值与快照一致
      ——已在 `services/analysis.py::create_report`：
      按 `source_path` 逐段解析快照 `content`，
      路径解析不了抛 `LLM_SCHEMA_INVALID`，
      值不一致抛 `EVAL_LOOKAHEAD_VIOLATION`
- [x] 校验引用是否指向本次 `snapshot_id`
      ——同处：`evidence.snapshot_id != market_snapshot_id` 即拒绝
- [x] 情景概率互斥与归一化校验
      ——`domain/analysis/report.py::ScenarioProbability`：
      `up/down/flat` 各在 `[0,1]`，总和与 1 的偏差 > `1e-6` 即报错
- [x] 数值、时间、结构化条件的程序校验
      ——同处：`observed_at` / `available_at` 超出快照时间边界
      即抛 `EVAL_LOOKAHEAD_VIOLATION`（前视偏差防护）

**验收**
- [ ] 建立固定场景内容验收集：趋势一致、震荡、多周期冲突、衍生品背离、数据缺失、Agent 超时、无明确机会
- [ ] 规则基线、单模型、多 Agent 的配对对照实验
- [ ] 记录 LLM 评审模型与版本（仅辅助）

## P5：调度与运行层（Phase 3A，M3）

- [x] 接入 APScheduler
      ——`services/scheduler_daemon.py` 已使用 APScheduler 注册间隔任务（异动扫描等）。
      此前"全仓零 import / 待接入"的记录已过时。
- [x] **依赖声明 vs 实际 import 对账进 CI**（L-26 的机制化对策，L-30 已落地）
      ——「声明未消费」已累计出现 **11 次**
      （L-03 / L-07a / L-16 / L-18 / L-19 / L-20 / L-21 / L-23 / L-26 / L-29
      及 `apscheduler` / `langgraph`），**不能再靠人记得查**。
      已新增 `src/aicrypto/config/dependency_audit.py`（**AST 分析**，非正则）：
      - `audit_dependencies()`——依赖声明 vs 实际 import；
      - `audit_settings_fields()`——`Settings` 字段 vs 消费方；
      - `check_dependency_usage()` / `check_settings_usage()`——返回不一致项；
      - `check_whitelist_reasons()`——白名单**每条必须有非空原因**
        （否则等于永久豁免）；同时检测**白名单已过期**
        （某条一旦有了消费方，CI 立刻要求删掉它）。
      回归测试：`tests/unit/test_dependency_usage.py`（29 项），
      并接入 CI 常规步骤 `Dependency & settings usage check`。
      **反向验证**：`scripts/verify_test_effectiveness.py`——
      对 20 个用例逐个施加「语义等价于目标缺陷」的补丁，
      确认每个用例**确实会失败**再恢复实现；
      该过程当场抓出 3 个「测试看起来有效、实际无效」的问题。
      顺带删除 5 个零消费且无计划的依赖：
      `python-multipart` / `tenacity` / `tomli-w` / `asyncpg` / `greenlet`
      （后两个来自 `postgres` extra——后端实际用**同步** `psycopg3`）。
- [x] `LLM_AGENT_MAX_TOKENS` 接入消费方（L-29）
      ——**2026-11-27 已接入**：多 Agent 路径用它做
      「单 Agent 单次最大 token」上限（PRD 24.2），
      见 `services/llm_agent.py`。
      **白名单条目已删除**——CI 已确认它被真实消费
- [x] 建立 `scheduled_jobs`、`job_runs`、`job_locks` 表与迁移（PRD 23.3）
      ——模型见 `infrastructure/database/models/scheduler.py`，迁移 `0008_scheduler_tables.py`
- [x] 定时综合分析（1h）与日报复盘（`config/base.toml` 已配置）
  - [x] 日报走 DEEP 档：`analysis_daily` 入队 `trigger=RETROSPECTIVE`，
        `tier_for_trigger` 解析为 DEEP（PRD 24.3）。其余定时任务保持 `SCHEDULED`/STANDARD。
        见 `services/scheduler_enqueue.py`，单测 `TestTriggerForJob`（含注入缺陷反向验证）。
- [~] 异动触发完整分析流程（PRD 22.6）
  - [x] CRITICAL 新事件与分析入队同事务（`services/anomaly_analysis.py`，幂等键 `anomaly:{event_id}`，`trigger=ANOMALY`）；单测 `tests/unit/test_anomaly_analysis.py`
  - [x] `analysis_runs.anomaly_event_id` 外键（迁移 `0010_analysis_runs_anomaly_link`），入队时直接写入；集成测试 `tests/integration/test_anomaly_analysis_link.py`
  - [x] 分析完成后推送「异动快报 + AI 解读」增强卡片（revision 1）：代码、单测与真库集成测试均已完成，见 P6 去重与升级投递条目
  - [ ] 登记 Signal / Prediction 后追加信号摘要（revision 2）
- [x] 异动扫描定时化（PRD 23.1.2）
  - 守护进程注册 `anomaly_scan` 间隔任务，间隔读 `ANOMALY_SCAN_INTERVAL_SECONDS`（默认 60s）。
  - 与分析调度解耦；锁与去重由 `run_anomaly_scan_once` 的 Redis 锁负责；`SKIPPED_LOCKED` 视为正常。
  - 已在真实环境验证：守护进程按 60s 触发 1 次，结果 `COMPLETE`，扫描后锁已释放。
  - 仍待验证：长期（数小时）稳定运行；异动事件真实落库与投递。
  - 已从依赖审计白名单移除 `ANOMALY_SCAN_INTERVAL_SECONDS`。
- [x] 补跑机制：错过任务记录为 `MISSED`，补跑标记 `BACKFILL`（`services/scheduler_core.py`，测试 `test_scheduler_missed.py`）
- [ ] 关机恢复：优先补数据，再生成当前分析（PRD 20.2 第 12 条）
- [x] 幂等与任务锁（`services/scheduler_lock.py`，同一 `job_id` 不并发）
- [ ] 验收：连续 3 天定时分析按时产出，展示结论变化与昨日复盘

## P6：通知渠道（Phase 3A/3B，飞书优先）

- [x] 飞书渠道连通性验证（测试消息业务码 `0`，延迟 474ms）
- [x] 飞书签名校验：`FEISHU_SECRET` 已在 `.env` 配置
      ——上线前需确认飞书机器人后台的签名开关与之一致（未在后台核实）
- [x] 将 Redis 去重、冷却接入真实运行链路（`anomaly_runner` 读取冷却键，投递成功后经 `notification_dispatch` 写入；`NOTIFY_DEDUP_TTL_SECONDS` / `NOTIFY_COOLDOWN_*` 已接线）
- [x] Redis 配额计数接入真实链路（`NOTIFY_DAILY_QUOTA` 按 UTC 日计数，投递前原子扣减；超限非 CRITICAL 置 `DEFERRED`，迁移 `0011_anomaly_deferred`）：纯函数 `domain/anomaly/quota.py`，适配器 `infrastructure/quota_state.py`，单测 `tests/unit/test_quota.py`，真 Redis 并发测试 `tests/integration/test_quota_redis.py`
- [ ] 三级配额模型：账户级、规则级、渠道级（PRD 22.4.4.2）
- [~] 去重键 `(fingerprint, revision)` 与 AI 解读升级投递（PRD 22.4.4.1）
  - [x] revision 1 生成与幂等（单测 `tests/unit/test_anomaly_revision.py`，集成 `tests/integration/test_anomaly_revision_link.py`）
  - [x] 升级卡片渲染：标题区分，附摘要 / 偏向 / 情景概率（标注主观估计）/ 依据 / 失效条件；降级仅显示原因（`infrastructure/notifications/render.py`，单测 `tests/unit/test_anomaly_card_render.py`）
  - [x] 投递层加载报告并判定正文类型（`infrastructure/notifications/service.py::_load_interpretation`）
  - [x] `_load_interpretation` 集成测试（FULL / 降级 BRIEF / run 缺失 / 报告未发布 / 首投 NONE）：`tests/integration/test_anomaly_interpretation_load.py`，真库 5 项通过
- [~] 合并策略（PRD 22.4.4.1 规则 3-5，已与负责人确认）
  - [x] 首投立即推送，满足 5 秒 SLO；AI 解读作为独立 revision 1 推送，标题不同
  - [ ] 同规则 WARN 的 30 秒窗口聚合合并（PRD 2136 行）：语义与 `AGGREGATE`（PRD 2076 行，"永不单独推送"）冲突，待 PRD 澄清，见 `遗留问题.md` L-39
- [ ] 免打扰（按用户时区）
- [x] 渠道状态表 `notification_channel_state`（令牌桶、企微 token 缓存、连续失败计数、健康度；迁移 `0016_notification_channel_state`，模型单测 `tests/unit/test_notification_channel_state_model.py`，真库约束测试 `tests/integration/test_notification_channel_state.py`）
- [x] 通知模板 `notification_templates`（第一步：仅内容层）：按 `(template_key, channel, version)` 版本化，`body` 存模板文本；迁移 `0017_notification_templates`，单测 `tests/unit/test_notification_template_model.py`，真库测试 `tests/integration/test_notification_templates.py`
  - [x] 第二步（内容接入）：`infrastructure/notifications/templates.py` 提供 `get_latest_body`（按 max(version) 取最新、按渠道隔离）与 `render_body`（`string.Template`，缺变量抛错）；`deliver_anomaly` 以 `anomaly_title` 模板覆盖飞书卡片标题，无模板或变量缺失时回退代码内置标题。单测 `tests/unit/test_notification_templates_render.py`，真库 `tests/integration/test_notification_template_lookup.py`
  - [x] 正文模板化：`anomaly_body`（事件主体）与 `anomaly_interpretation`（AI 解读，仅 FULL）两个键，每个独立回退到代码文案；降级（BRIEF）一律使用代码降级文案。单测扩充至 `tests/unit/test_notification_templates_render.py`（共 12 个用例）
  - [ ] Jinja2 渲染：未引入依赖，待确认是否需要条件分支、循环等能力后再决定
  - [ ] 模板内容的初始化与管理接口（后续步骤）
- [ ] 死信重试由调度中心驱动
- [ ] 推送失败有重试与降级，记录 `notification_events`
- [ ] 测试接口 `channel` 必填，测试消息不向真实接收人广播（PRD 22.8、31.9）
## P7：预测追踪与评估（Phase 4–5，M4、M5）

> 本轮修复（已通过 `tests/unit` + `tests/integration` 全量：1451 passed）：
> - 评估方向映射：数据库 `UP/DOWN/NEUTRAL` 显式映射为评估域 `LONG/SHORT/NEUTRAL`（`evaluation_aggregator._to_predicted_direction`），修复 UP/DOWN 预测无法评估的问题
> - 信号登记补写 `created_at` / `updated_at`（NOT NULL）
> - 评估与预测路径的朴素 `utcnow()` 统一改为 `clock_now()`
> - 集成测试统一为 PostgreSQL 事务回滚（SQLite 无法渲染 ARRAY 列），`test_evaluation_e2e.py` / `test_prediction_lifecycle.py` 改为同步栈
> - 待确认：基准价超过 5 秒窗口时直接拒绝登记（`signal_manager._get_reference_price`），与"陈旧但警告"的旧测试意图不一致；现按 PRD 33.2 的 ≤5s 口径断言拒绝。若需改为"警告但登记"，需调整查询窗口。

**口径先行（必须早于追踪代码）**
- [ ] 按 PRD 第 33 章定稿评估口径：基准价 P0、方向阈值 θ=0.30%、Brier、区间与覆盖率、MFE/MAE、失效判定
- [ ] 确定方向标签阈值 θ（PRD 28.2 第 9 项）
- [ ] 口径版本化（`evaluator_version`）
- [ ] 最小样本量 `N_min` 与 `INSUFFICIENT_SAMPLE` 行为
- [ ] 重叠预测窗口去重（重叠 > 50%）

**追踪与生命周期**
- [x] 建立 `signals`、`predictions` 表与迁移（PRD 第 30.5 节）
      ——模型 `infrastructure/database/models/evaluation.py`，迁移 `0013_evaluation_tables`；
      `services/signal_manager.py` / `services/prediction_manager.py` 为写入方
- [ ] 分析报告登记 `prediction_ids`
      ——`PredictionManager.register_prediction` 已实现，但**生产链路无调用方**（2026-12-01 grep 确认），需接入分析报告流程
- [x] 到期自动判定对错——`services/batch_evaluation.py` + 调度任务 `register_evaluation_batch`
- [ ] 全量 Shadow Tracking，避免只评估成交信号（PRD 17）

**评估**
- [x] 方向准确率、区间命中率、MFE/MAE 实现端到端流程
      ——`services/evaluation_aggregator.py`、`domain/evaluation/evaluation_spec.py`，
      迁移 `0014_prediction_evaluations`；前端 `/evaluation/{accuracy,brier,rules,heatmap}`
- [~] 异动规则评估写入（`anomaly_evaluations`）
      ——2026-12-11 已实现已收盘 K 线方向判定，按规则版本 × 资产 × 市场 × horizon × UTC 窗口独立聚合；
      `ANOMALY_EVAL_HORIZONS`（1h/4h）分别统计，未到期、缺口及 NEUTRAL 跳过，revision 与重叠窗口去重；
      样本不足仍返回 `accuracy=NULL`，不虚构准确率。相关单测 149 项通过。
      迁移 `0018_anomaly_eval_horizon` 新增 `horizon` / `rule_version` 及分组唯一约束；2026-12-11 已备份并在本地真实数据库执行，字段及约束核对通过。
      待补真实调度链路验收；PRD 30.9.3 草案的事件级 `anomaly_event_id` / `ret_pct` / `reversal`
      与现有规则级聚合表的差异仍需定稿，不能认定事件级明细已实现。
- [ ] 内容质量检查（PRD 5.2.1）
- [ ] 按 Agent、模型、Prompt、市场状态维度分组
      ——（部分已由 `evaluation_aggregator` 的 Agent × 模型 × 资产分组覆盖，Prompt 维度待补）
- [ ] 回测与实盘特征一致性：单一实现源 + `feature_version` 逐值测试（PRD 第 38 章，Phase 5）

## P8：前端 Dashboard（Phase 3、6）

**已有**：首页、分析详情页、分享页 `/s/[id]`

**已脱离占位（2026-12-01 代码核实）**
- [x] `/jobs` 任务运行历史（`api/routers/v1/jobs.py`）
- [x] `/anomalies` 与 `/anomalies/[id]` 异动列表与详情（`api/routers/v1/anomalies.py`）
- [x] `/notifications`（通知记录，`api/routers/v1/deliveries.py`）
- [x] `/predictions` 与 `/predictions/[id]`（`api/routers/v1/predictions.py`）
- [x] `/agents` 与 `/agents/[name]`（`api/routers/v1/agents.py`）
- [x] `/opportunities` 机会列表（`api/routers/v1/opportunities.py`）
- [x] `/evaluation` 及 accuracy / brier / rules / heatmap 子页（`api/routers/v1/evaluation.py`）
- [x] `/analysis/[analysisId]`、`/s/[id]` 分享页

**仍为占位页（PlaceholderPage，2026-12-01 核实）**
- [ ] `/system` 系统健康（调用 `/api/v1/system/events`，前端仍是占位）
- [ ] `/performance` 评估面板（与 `/evaluation` 功能重叠，待决定是否合并）
- [ ] `/notifications/prefs` 推送偏好（后端 `/api/v1/notifications/preferences` 已存在）
- [ ] `/markets/[symbol]` 市场详情，K 线与指标叠加（后端 `/api/v1/market/candles` 已存在）
- [x] `/research`（2026-12-11）：已实现鉴权只读 `/api/v1/research/similar`，默认 SPOT/1h/24 根窗口；价格形态 60% + 波动 20% + 成交量 20% 确定性相似度，返回算法版本与分项。仅使用已收盘数据、过滤缺口、不与当前窗口重叠、抑制重复匹配，限制扫描上限；数据不足/无匹配显式提示，表单错误有提示。单元/接口测试与前端类型/组件测试通过；非持久化研究报告、非 OI/Funding 联合检索，不预测未来。
- [~] `/experiments`、`/experiments/[id]`（2026-12-11）：已接入离线配对实验产物只读列表/详情与真实 API，展示成功失败、耗时、token、成本及逐快照对照。35 项后端测试通过、1 项 Windows 符号链接测试跳过；异步创建、数据库实验模型/通用回测管理仍未实现。
- [ ] `/paper`（Phase 7–8，暂缓）

**横向要求**
- [ ] 每个页面实现六种视图态（PRD 35.4）
- [ ] 数据质量前端表达（PRD 35.5）
- [ ] 评估页强制规则（PRD 35.7）
- [ ] 移动端阅读与鉴权流程实测（PRD 35.9，移动端为主要入口时必须验收）
- [ ] 图表约定（PRD 35.8）
- [ ] 分析阅读完善：历史复盘、相较上次变化（Phase 6）

## P9：安全与运维

- [ ] 确认 `docker-compose` 端口绑定 `127.0.0.1`（PRD 34.5）
- [ ] 家用宽带固定出口方案（PRD 28.2 第 2 项）
- [ ] **换网络环境补验 futures WS 与现货 REST**（L-08、L-09）：
      本机 `fstream.binance.com` 与 `api.binance.com` 的 REST/WS 均不通，
      衍生品实时流与基差双侧采集未经实盘验证
- [ ] 密钥轮换流程（PRD 34.9）
- [ ] 工具权限矩阵与 Tool Gateway（PRD 10.5、34.8）
- [ ] 备份策略与保留策略（PRD 27.3、37.7）
      —— 保留策略的**执行部分**见 L-03 / L-04（2026-12-01 核实：已由 `services/retention.py` 执行并注册为调度任务）
- [ ] 核对 `.env` 不入库（`.gitignore`）
- [ ] 指标埋点覆盖业务侧调用（PRD 37.2）
- [ ] 日志脱敏校验（`common/redaction.py`）
- [ ] 结构化日志与告警（PRD 37.5、37.6）

## P10：数据库迁移补齐

- [ ] 核对 PRD 第 30.9 节完整表清单，补齐缺失表
- [x] 调度表 `scheduled_jobs`、`job_runs`、`job_locks` 已建（`0008_scheduler_tables`）
- [x] 评估相关表已建：`signals`、`predictions`、`anomaly_evaluations`、`prediction_evaluations`（迁移 `0013`–`0015`）
- [x] `notification_channel_state` 已建（`0016_notification_channel_state`）
- [x] `notification_templates` 已建（`0017_notification_templates`，第一步仅内容层）
      （`model_pricing` 已于 `0006_model_pricing` 建立）
- [ ] 核对已有表与 PRD 第 30 章字段、索引、CHECK 约束一致

## 待实验校准的参数（不阻断开发，需数据支撑）

- [ ] 异动阈值（PRD 22.2）
- [ ] 冷却窗口与每日配额（初值 60）
- [ ] 方向阈值 θ（初值 0.30%，满 200 条样本后按资产校准）
- [ ] 各预测时间窗口与 K 线回看长度（PRD 18.1）
- [ ] 置信度阈值与价格区间宽度
- [ ] 模型档位映射（PRD 28.2 第 6 项；日预算上限暂缓，见延后清单）
- [ ] 全链路分析 SLO（p95 < 90s，硬上限 300s）

## 明确延后（不阻断 MVP）

- [ ] Freqtrade Dry-run PoC（Phase 7，PRD 28.2 第 7 项）
- [ ] 三账户隔离与执行评估（Phase 8）
- [ ] 经济性轨道与完整回测（Phase 6A，P1）
- [ ] 企业微信渠道（P1，暂不做）：自建应用与微信插件（PRD 22.5、28.2 第 3 项）、群机器人 Webhook、企微一次性公网回调入口（PRD 34.6）
- [ ] LLM 成本优化（暂不做，仅保留成本分析）
      ——**2026-12-01 决定：继续保持「只记录、不设限」**。
      用户决定待项目运行一段时间、积累真实成本数据后再决定是否启用硬上限，
      因此强制执行 `LLM_DAILY_TOKEN_BUDGET` 与 `LLM_DAILY_COST_BUDGET_USD`、
      超限降级顺序（停 DEEP → STANDARD 降 LIGHT → 关闭非关键 Agent → 仅确定性结论，PRD 24.2）、
      模型档位成本调优**均不在当前范围**。
      两个预算配置项继续留在 `dependency_audit.DEFAULT_WHITELIST`，
      原因需写明「待真实成本数据后再决定」，而不是掉出白名单导致 CI 报「声明未消费」。
      观测手段已就绪：`scripts/report_llm_costs.py` 可持续给出真实成本基线。
- [ ] 现货信号接入（PRD 18）
- [ ] 相似行情检索、研究实验工作台（P1）

## 2026-12-10 审计后新增待办

- [x] **修复调度 tick 与 async daemon 入口错配（L-40）**：已恢复同步 `main() -> int` 单次 tick，由 `scheduler_daemon.py` 负责常驻；新增同步入口、禁用开关、窗口计算/入队/对账回归测试，相关 80 项单测及 Ruff 通过。
- [ ] **调度真实环境验收（L-40）**：在受控环境确认补数、`job_runs`/分析入队与对账结果；本轮仅完成 mock 单测，不等同全链路运行验收。
- [x] **预测注册闭环（L-40，2026-12-11 受控验收）**：正常单/多 Agent 报告无真实降级时发布为 `COMPLETE`；明确中文时长、方向归一和非法 horizon 隔离已完成。报告登记预测时按显式 `published_at` 冻结发布前 5 秒内的有效成交价与时刻，排除未来/迟到/陈旧成交；缺价保留报告和预测审计记录，并直接标记 `SKIPPED_NO_BASE`。独立 PostgreSQL 已验证窗口计算/幂等入队 → multi worker（模拟模型）→ 预测 → 到期评估写库及重复执行幂等；异动 1h/4h 独立写库通过。真实行情补数、真实模型和常驻进程不在本次受控验收范围。
- [~] **异动扫描锁模式兼容（L-40）**：已去除 `anomaly_runner` 仅允许 local 的错误限制，并统一采用 `DistributedLock` 配置选择 advisory/local；新增 runner 锁占用/异常释放、Redis 生命周期回归，锁/预测/成本组合 74 项通过，调度锁及 scheduler 相关 95 项通过。真实环境异动落库验收仍待执行。
- [~] **评估链路补齐（L-40）**：实现空返回评估接口、分组聚合和 anomaly evaluation 写入。
      本轮已完成 anomaly evaluation 写入与按 horizon 隔离的异动后方向判定（见 P7「异动规则评估写入」）；空返回评估接口已补齐，迁移 0018 已在本地真实库完成，真实调度链路仍待验收。
- [~] **通知治理闭环（L-40，2026-12-11 补齐）**：自动投递已消费偏好表 `daily_quota/channel_enabled/delivery_mode`，表不存在时才使用默认值；渠道关闭或路由无可用目标时不扣配额、不发送。当前仅实现飞书，`broadcast/first_success` 均只发送飞书，`severity_routing` 不会将未实现渠道静默降级到飞书。已覆盖退避重试、不可重试错误、耗尽写死信及服务层死信重放；未关联异动的死信不能重新渲染。通知/配额/自检契约针对性回归 58 passed，改动通知模块 Ruff 通过，全部模拟发送。死信列表与手动重发 API 已接入并有模拟重发契约测试；仍待 Dashboard 与调度中心接入死信重放、三级配额、静默时段用户时区核实及真实投递验收；不据此认定完整通知治理完成。
- [~] **调度补跑/重试、指标埋点、测试隔离与 cost report 断言**：`test_cost_report` 历史行断言已修复并在本地测试库 8 项通过；其余调度真实调用路径、指标及集成测试隔离仍待核实。
- [~] **部署入口与数据仓库卫生（2026-12-11 复核）**：Compose 仅编排数据库/Redis，README 已补充独立进程运行方式；worker 新增 `--mode single|multi`（默认 single）与 `--once`（会消费真实队列任务，并非 dry-run），入口回归 4 项通过。数据库 dump 已从 Git 索引移除并加入 `backups/`、`*.dump`、`*.backup` 忽略规则，本地文件保留；历史提交未重写。14:28 复验 Docker PostgreSQL/Redis 已 healthy，本地库备份后由 0015 升至 0018，字段与约束核对通过；应用 TestClient 使用真实依赖验证 `/health`、`/ready` 均 200。独立 HTTP 服务及常驻进程验收仍未完成。生产进程管理器的健康检查、自动重启和日志仍待验证。
- [x] **通知自检统一响应（2026-12-11）**：`POST /api/v1/notifications/test` 现在返回 `data/meta` 信封，模拟投递契约测试通过；未发送真实消息。
- [ ] **重新核实上一轮审计中的前端/CI/指标结论（L-41）**，确认后再改动。

## 建议执行顺序

1. **P0 工程底座**：CI 与测试基线，后续改动才有保护
2. **P1 + P2 数据层**：WebSocket、缺口检测、衍生品与盘口，这是所有上游的前置条件
3. **P3 异动**：数据到位后补规则并回放校准
4. **P4 LLM**：先做成本记录与分析，再拆多 Agent（成本优化暂缓）
5. **P5 调度 + P6 通知**：达成「每天有结论」（M3）
6. **P7 口径 → 追踪 → 评估**：严格按 PRD 第 33 章先定口径，避免不可逆的数据债（M4、M5）
7. **P8 前端**：随各阶段同步交付，不要留到最后
8. **P9、P10** 穿插进行

