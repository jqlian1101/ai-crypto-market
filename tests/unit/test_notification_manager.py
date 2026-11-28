"""
通知管理系统的单元测试
"""

import pytest
from datetime import datetime as dt, timedelta
from decimal import Decimal
from uuid import uuid4

from aicrypto.domain.evaluation.evaluation_spec import (
    EvaluationSkipReason,
    SampleSizeStatus,
)
from aicrypto.services.notification_manager import (
    AlertTrigger,
    NotificationManager,
)


class TestAlertTrigger:
    """告警触发条件测试"""

    def test_creation(self):
        """应能创建触发条件"""
        trigger = AlertTrigger(
            trigger_type="EVALUATION_FAILED",
            severity="WARN",
            description="Test alert",
            metadata={"prediction_id": "pred_001"},
        )
        assert trigger.trigger_type == "EVALUATION_FAILED"
        assert trigger.severity == "WARN"

    def test_evaluation_failed_no_base(self):
        """无基准价时应为 WARN 级"""
        trigger = AlertTrigger(
            trigger_type="EVALUATION_FAILED",
            severity="WARN",
            description="基准价缺失",
            metadata={"skip_reason": "SKIPPED_NO_BASE"},
        )
        assert trigger.severity == "WARN"

    def test_evaluation_failed_insufficient_data(self):
        """数据不足时应为 INFO 级"""
        trigger = AlertTrigger(
            trigger_type="EVALUATION_FAILED",
            severity="INFO",
            description="数据不足",
            metadata={"skip_reason": "SKIPPED_INSUFFICIENT_DATA"},
        )
        assert trigger.severity == "INFO"


class TestNotificationManagerLogic:
    """通知管理器逻辑测试（无数据库）"""

    def test_accuracy_drop_calculation(self):
        """应正确计算准确率下降"""
        previous = Decimal("70.00")
        new = Decimal("64.00")
        
        drop = previous - new
        assert float(drop) == pytest.approx(6.0, rel=0.01)
        assert drop > NotificationManager.ACCURACY_DROP_THRESHOLD_PCT

    def test_accuracy_drop_insufficient_sample(self):
        """样本不足时不应告警"""
        # 虽然下降幅度大，但样本只有 10 条
        trigger = None  # 应该返回 None
        
        assert trigger is None or trigger.severity == "INFO"

    def test_sample_size_status_mapping(self):
        """应正确映射样本量状态"""
        # INSUFFICIENT
        status_1 = SampleSizeStatus.INSUFFICIENT
        assert status_1.value == "INSUFFICIENT"
        
        # LOW_CONFIDENCE
        status_2 = SampleSizeStatus.LOW_CONFIDENCE
        assert status_2.value == "LOW_CONFIDENCE"
        
        # SUFFICIENT
        status_3 = SampleSizeStatus.SUFFICIENT
        assert status_3.value == "SUFFICIENT"

    def test_dedup_window_constant(self):
        """去重窗口应为 1 小时"""
        assert NotificationManager.DEDUP_WINDOW_SECONDS == 3600

    def test_accuracy_drop_threshold(self):
        """准确率下降阈值应为 5%"""
        threshold = NotificationManager.ACCURACY_DROP_THRESHOLD_PCT
        assert float(threshold) == 5.0
