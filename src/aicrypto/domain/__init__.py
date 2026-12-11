"""领域层：不依赖数据库或网络的领域模型与纯领域逻辑。

当前模块按职责划分：

- :mod:`aicrypto.domain.market` —— 行情质量、指标、结构与衍生品计算
- :mod:`aicrypto.domain.analysis` —— Agent 输出、分析报告与快照
- :mod:`aicrypto.domain.anomaly` —— 异动规则、去重、配额与 revision
- :mod:`aicrypto.domain.evaluation` —— 评估口径、指标与异动结果
- :mod:`aicrypto.domain.research` —— 历史相似性计算

信号与预测生命周期的应用编排位于 services，ORM 模型位于
infrastructure.database.models；PRD 中的规划目录不等同于现有模块。
"""
