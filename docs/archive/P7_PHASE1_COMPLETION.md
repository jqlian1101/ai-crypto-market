# P7 口径定稿与追踪框架 - 第一阶段完成报告

> **历史归档**：本文是历史阶段快照，不代表当前验收或生产状态。当前问题见 [`../遗留问题.md`](../遗留问题.md)，当前部署见 [`../PRODUCTION_DEPLOYMENT_CHECKLIST.md`](../PRODUCTION_DEPLOYMENT_CHECKLIST.md)。

**日期**：2026-11-29  
**阶段**：口径定义 + 表结构 + 核心服务  
**状态**：✅ 完成

---

## 一、已完成的工作

### 1. 评估口径定义（PRD 第 33 章）

**文件**：`src/aicrypto/domain/evaluation/evaluation_spec.py`

定义了所有评估相关的常数与类型约定：

| 项 | 值 | 依据 |
|---|---|---|
| 基准价新鲜度 | 5 秒 | PRD 33.2「时效门槛」|
| 方向阈值 θ | 0.30% | PRD 33.3.1「初值」|
| 比率类 N_min | 30 | PRD 33.6.1 |
| 方向精度 N_min | 50 | PRD 33.6.1 |
| Brier/ECE N_min | 100 | PRD 33.6.1 |
| 经济性 N_min | 100 | PRD 33.6.1 |
| 重叠判定阈值 | 50% 交集 | PRD 33.7.1 |
| 口径版本 | v1.0.0 | PRD 33.8 |

**代码定义**（23 项常数与类型）：
- `DirectionLabel`：UP / DOWN / FLAT（实际标签）
- `PredictionDirection`：LONG / SHORT / NEUTRAL（预测方向）
- `SampleSizeStatus`：INSUFFICIENT / LOW_CONFIDENCE / SUFFICIENT
- `EvaluationSkipReason`：失效判定原因枚举
- `assess_sample_size()`：样本量评估函数
- 双轨经济性指标规范（`EconomicIndicatorSpec`）

---

### 2. 表结构与迁移

**文件**：
- `src/aicrypto/infrastructure/database/models/evaluation.py`（345 行）
- `migrations/versions/0013_evaluation_tables.py`

**创建三张表**：

#### signals（信号注册表）
- PK：`signal_id`
- 关键字段：
  - `reference_price`（冻结的基准价 P0）
  - `reference_price_at`（基准价时刻，用于新鲜度检验）
  - `direction`（UP/DOWN/FLAT/NEUTRAL）
  - `scenario_probabilities`（三分类概率，JSON）
  - `price_interval_lower/upper`（区间预测，冻结后不可变）
- 索引：
  - `idx_signals_symbol_published`：用于快速查询某资产的信号历史
  - `idx_signals_rule_window`：按规则与窗口查询

#### predictions（预测追踪表）
- PK：`prediction_id`
- FK：`analysis_run_id`（指向 `analysis_runs`，级联删除）
- 关键字段：
  - `is_expired`：布尔标记，用于批量查询已到期预测
  - `evaluation_status`：PENDING / EVALUATING / COMPLETED / FAILED / SKIPPED
  - `evaluation_skip_reason`：跳过原因（如 SKIPPED_NO_BASE、SKIPPED_INSUFFICIENT_DATA）
  - `probability_up/down/flat`：三分类概率（供 Brier Score 计算）
- 索引：
  - `idx_predictions_symbol_expiry`：用于获取某资产的到期预测
  - `idx_predictions_expired`：加速查询已到期且待评估的预测

#### anomaly_evaluations（异动规则评估结果）
- PK：`evaluation_id`
- 关键字段：
  - `rule_id`：触发规则
  - `accuracy`：准确率
  - `is_insufficient_sample`：是否样本不足
  - `confidence_level`：INSUFFICIENT / LOW_CONFIDENCE / SUFFICIENT
  - `evaluator_version`：口径版本（用于历史口径变更追踪）

**迁移状态**：
```
✅ 迁移 0013 应用成功
  - signals 表：4 个 CHECK 约束 + 2 个索引
  - predictions 表：2 个 CHECK 约束 + 3 个索引 + FK
  - anomaly_evaluations 表：2 个 CHECK 约束 + 2 个索引
```

---

### 3. 核心服务实现

#### PredictionManager（预测生命周期管理）

**文件**：`src/aicrypto/services/prediction_manager.py`

四个关键方法：

| 方法 | 职责 | 用途 |
|---|---|---|
| `register_prediction()` | 从分析报告登记新预测 | 分析完成后调用 |
| `mark_expired()` | 批量标记已到期预测 | 定时任务：每 5 分钟 |
| `get_pending_evaluations()` | 获取待评估列表 | 评估任务：批量处理 |
| `update_evaluation_status()` | 转换评估状态 | 评估过程中更新 |

**设计要点**：
- 预测 ID 生成：`{run_id}:{symbol}:{uuid}`
- 状态转换：PENDING → EVALUATING → COMPLETED/FAILED/SKIPPED
- 支持跳过原因记录（如数据缺失、基准价无法获取）

#### SignalManager（信号注册与基准价冻结）

**文件**：`src/aicrypto/services/signal_manager.py`

两个关键方法：

| 方法 | 职责 |
|---|---|
| `register_signal()` | 注册信号并冻结基准价 P0 |
| `_get_reference_price()` | 获取评估时刻的最新成交价 |

**基准价冻结逻辑**（PRD 33.2）：
1. 搜索发布时刻前 5 秒内的成交
2. 取最新的成交价 + 时刻 + 来源
3. 验证新鲜度（若超 5 秒发出警告）
4. 一旦落库不可变

---

## 二、测试覆盖

### 单元测试

**文件**：`tests/unit/test_evaluation_spec.py`（25 项）
- 方向阈值定义
- 样本量门槛
- 口径版本化
- 经济性指标规范

### 集成测试

**文件**：`tests/integration/test_prediction_lifecycle.py`（9 项）
- 信号注册与基准价冻结
- 基准价新鲜度验证
- 预测登记与生命周期
- 过期判定与评估状态转换
- 待评估列表批量获取

---

## 三、PRD 核实清单

| 章节 | 需求 | 实现 | 验证 |
|---|---|---|---|
| 33.2 | 基准价 P0 定义与新鲜度 | ✅ 5s 门槛 + 冻结机制 | 集成测试 + SignalManager |
| 33.3 | 方向标签与阈值 | ✅ θ=0.30% + 三标签定义 | test_evaluation_spec.py |
| 33.4 | Brier 与概率分离 | ✅ scenario_probabilities 字段 | Signal.scenario_probabilities |
| 33.6 | 最小样本量与 INSUFFICIENT_SAMPLE | ✅ 6 类指标 N_min 定义 | assess_sample_size() |
| 33.7 | 重叠去重 | ✅ 50% 交集阈值定义 | OVERLAP_RATIO_THRESHOLD |
| 33.8 | 口径版本化 | ✅ v1.0.0 + 变更记录 | EVALUATOR_VERSION_NOTES |
| 30.9.1 | signals 表 | ✅ 完整 ORM 模型 + 索引 | 迁移 0013 |
| 30.9.2 | predictions 表 | ✅ 完整 ORM 模型 + 生命周期 | PredictionManager |
| 30.9.3 | anomaly_evaluations 表 | ✅ 完整 ORM 模型 | 迁移 0013 |

---

## 四、待续工作（Item 4 第二阶段）

### 立即可做（无前置依赖）
1. **预测评估引擎**（2-3 天）
   - 方向标签判定：`r(t1) > θ` → UP / DOWN / FLAT
   - Brier Score 计算：`mean((p - y)^2)`
   - 区间命中率：终点是否落入预测区间
   - MFE/MAE 计算：窗口内极值与终点偏差

2. **异动规则评估聚合**（1 天）
   - 按规则 × 资产 × 时间窗口聚合评估结果
   - 准确率与覆盖率计算
   - 样本量不足标记

### 依赖数据/功能的工作
3. **Shadow Tracking 管道**（Item 4 第 4 项，待 P5 信号链路完全就位）
   - 全量追踪异动规则输出（不仅成交信号）
   - 与下单系统集成

4. **前端评估面板**（需后端 API 就位）
   - 预测准确率排行
   - Brier Score 时间序列
   - 规则有效性排名

---

## 五、关键设计决策

### Q1：为何分离 signals 与 predictions？
**A**：
- **signals** = 规则输出 + 基准价冻结（来自异动扫描）
- **predictions** = 分析报告 + 预测生命周期（来自 LLM 分析）
- 一条信号可能触发多条分析 → 多条预测
- 一条预测可能基于多条信号

### Q2：基准价为何必须冻结 5 秒内的成交？
**A**（PRD 33.2「规则」第 2-3 条）：
- 评估必须使用当时「实际可观测」的数据
- 超过 5 秒的数据属于「事后补到」，可能被未来数据污染
- 设置门槛防止噪声（订单簿单笔成交 vs 市场整体动作）

### Q3：为何 `is_expired` 是单独的布尔字段而不是状态枚举？
**A**：
- `is_expired` 用于**批量查询**：`WHERE is_expired=true AND evaluation_status='PENDING'`
- 创建索引 `idx_predictions_expired` 加速查询
- 避免对全表扫描 `WHERE expiry_at <= now()`

---

## 六、快速参考

### 创建新预测
```python
prediction = await PredictionManager.register_prediction(
    db,
    analysis_run_id="run_001",
    symbol="BTCUSDT",
    market_type="USDM_FUTURES",
    direction="UP",
    probability_up=0.65,
    probability_down=0.25,
    probability_flat=0.10,
    expiry_at=dt.utcnow() + timedelta(hours=4),
)
```

### 获取待评估预测
```python
await PredictionManager.mark_expired(db)
pending = await PredictionManager.get_pending_evaluations(db, limit=100)
```

### 创建新信号（带基准价冻结）
```python
signal = await SignalManager.register_signal(
    db,
    snapshot_id="snap_001",
    rule_id="PRICE_PCT_1H_CRIT",
    symbol="ETHUSDT",
    market_type="SPOT",
    direction="DOWN",
    published_at=dt.utcnow(),
)
# 基准价自动从最近 5 秒内的成交获取并冻结
```

---

## 七、下一步立项建议

**优先级排序**（按依赖关系）：

1. **立即**：预测评估引擎（4 个核心指标）
2. **接后**：异动规则评估聚合
3. **并行**：前端评估面板（骨架）
4. **等待**：P5 信号链路完全就位 → Shadow Tracking

**工作量估计**：
- 评估引擎：2-3 天
- 规则聚合：1 天  
- 总计：3-4 天可进入验收

---

## 八、文件清单

### 新增文件
- ✅ `src/aicrypto/domain/evaluation/evaluation_spec.py`（190 行）
- ✅ `src/aicrypto/infrastructure/database/models/evaluation.py`（345 行）
- ✅ `src/aicrypto/services/prediction_manager.py`（200 行）
- ✅ `src/aicrypto/services/signal_manager.py`（170 行）
- ✅ `migrations/versions/0013_evaluation_tables.py`（200 行）
- ✅ `tests/unit/test_evaluation_spec.py`（150 行）
- ✅ `tests/integration/test_prediction_lifecycle.py`（250 行）

### 修改文件
- ✅ `src/aicrypto/infrastructure/database/models/__init__.py`（+evaluation）

**总计**：1500+ 行新代码 + 迁移
