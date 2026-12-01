"""
API 路由集成测试

验证所有新增的 15 个端点
"""

from datetime import datetime as dt
from datetime import timedelta
from decimal import Decimal
import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from aicrypto.api.app import create_app
from aicrypto.common.clock import now as clock_now
from aicrypto.config.settings import Settings
from aicrypto.infrastructure.database.models.analysis import AgentRun
from aicrypto.infrastructure.database.models.anomaly import AnomalyEvent, AnomalyRule
from aicrypto.infrastructure.database.models.evaluation import (
    Prediction,
)
from aicrypto.infrastructure.database.models.report import AnalysisRunRecord
from aicrypto.infrastructure.database.models.notification import NotificationEvent
from aicrypto.infrastructure.database.models.scheduler import JobRun, ScheduledJob
from aicrypto.infrastructure.logging import get_logger

logger = get_logger(__name__)


@pytest.fixture
def test_db():
    """PostgreSQL 事务回滚 fixture（与 test_analysis_lifecycle 同一范式）。

    SQLite 无法渲染 ``agent_versions.tool_allowlist`` 的 ARRAY 列，因此必须用 PG。
    表结构由 alembic 迁移（head）提供，这里不 create_all / drop_all；
    每个测试在外层事务中执行，结束时整体回滚，不留下任何数据。
    """
    url = os.getenv("ANALYSIS_TEST_DATABASE_URL")
    if not url:
        pytest.skip("设置 ANALYSIS_TEST_DATABASE_URL 以执行 PostgreSQL 集成测试")
    engine = create_engine(url)
    connection = engine.connect()
    transaction = connection.begin()
    # join_transaction_mode="create_savepoint"：commit() 只提交保存点，外层事务整体回滚
    db = Session(connection, expire_on_commit=False, join_transaction_mode="create_savepoint")
    try:
        yield db
    finally:
        db.close()
        transaction.rollback()
        connection.close()
        engine.dispose()


def _make_analysis_run(db: Session, now: dt) -> str:
    """创建满足 predictions.analysis_run_id 外键的父 analysis_runs 记录，返回其 run_id。"""
    run_id = f"run_{uuid4().hex[:8]}"
    db.add(
        AnalysisRunRecord(
            run_id=run_id,
            analysis_id=f"analysis_{uuid4().hex[:8]}",
            symbol="BTCUSDT",
            market_type="SPOT",
            trigger="MANUAL",
            created_at=now,
        )
    )
    db.flush()
    return run_id


def _ensure_anomaly_rule(db: Session, rule_id: str, now: dt) -> None:
    """创建满足 anomaly_events.(rule_id, rule_version) 外键的父 anomaly_rules 记录。"""
    if db.get(AnomalyRule, (rule_id, "v1")) is not None:
        return
    db.add(
        AnomalyRule(
            rule_id=rule_id,
            rule_version="v1",
            category="PRICE",
            description="integration test rule",
            severity="WARN",
            push_mode="AGGREGATE",
            params={},
            asset_overrides={},
            effective_from=now,
            created_at=now,
            change_note="integration test",
        )
    )
    db.flush()


def _ensure_scheduled_job(db: Session, job_id: str, now: dt) -> None:
    """创建满足 job_runs.job_id 外键的父 scheduled_jobs 记录。"""
    if db.get(ScheduledJob, job_id) is not None:
        return
    # ck_scheduled_jobs_trigger：cron_expr 与 interval_seconds 至少其一非空
    db.add(ScheduledJob(job_id=job_id, job_type="INTERVAL", interval_seconds=600, updated_at=now))
    db.flush()


@pytest.fixture
def client(test_db: Session):
    """使用测试数据库的 FastAPI 测试客户端。"""

    # 重写依赖注入，使用测试数据库
    def get_db_override():
        yield test_db

    from aicrypto.infrastructure.database.session import get_db

    # 显式传入 Settings，不依赖全局环境变量（与 test_analysis_lifecycle 一致）
    settings = Settings(
        _env_file=None,
        DATABASE_URL=os.environ["ANALYSIS_TEST_DATABASE_URL"],
        REDIS_URL="redis://127.0.0.1:16379/0",
        AUTH_ENABLED=False,
    )
    app = create_app(settings)
    app.dependency_overrides[get_db] = get_db_override

    with TestClient(app) as client:
        yield client

    app.dependency_overrides.clear()


class TestEvaluationEndpoints:
    """P7 评估系统路由测试"""

    def test_evaluation_summary(self, test_db: Session, client: TestClient):
        """测试 GET /api/v1/evaluation/summary"""
        logger.info("Testing GET /api/v1/evaluation/summary...")

        # 创建一些测试数据
        now = clock_now()
        prediction = Prediction(
            prediction_id=f"pred_{uuid4().hex[:8]}",
            analysis_run_id=_make_analysis_run(test_db, now),
            published_at=now,
            symbol="BTCUSDT",
            market_type="SPOT",
            prediction_window_start=now,
            prediction_window_end=now + timedelta(hours=1),
            direction="UP",
            confidence=Decimal("0.75"),
            reference_price=Decimal("42000"),
            reference_price_at=now,
            expiry_at=now + timedelta(hours=1),
            is_expired=False,
            evaluation_status="PENDING",
            created_at=now,
            updated_at=now,
        )
        test_db.add(prediction)
        test_db.commit()

        response = client.get("/api/v1/evaluation/summary")
        assert response.status_code == 200
        data = response.json()
        assert "meta" in data
        assert "data" in data
        assert data["data"]["total_predictions"] >= 1
        logger.info("✅ Evaluation summary test passed")

    def test_evaluation_accuracy_ranking(self, client: TestClient):
        """测试 GET /api/v1/evaluation/accuracy-ranking"""
        logger.info("Testing GET /api/v1/evaluation/accuracy-ranking...")

        response = client.get("/api/v1/evaluation/accuracy-ranking?limit=10")
        assert response.status_code == 200
        data = response.json()
        assert "meta" in data
        assert "data" in data
        assert isinstance(data["data"], list)
        logger.info("✅ Accuracy ranking test passed")

    def test_evaluation_summary_params(self, client: TestClient):
        """测试参数验证"""
        logger.info("Testing parameter validation...")

        # 测试无效的 limit
        response = client.get("/api/v1/evaluation/accuracy-ranking?limit=1000")
        assert response.status_code == 422  # 验证错误

        logger.info("✅ Parameter validation test passed")


class TestPredictionEndpoints:
    """预测管理路由测试"""

    def test_predictions_list(self, test_db: Session, client: TestClient):
        """测试 GET /api/v1/predictions"""
        logger.info("Testing GET /api/v1/predictions...")

        # 创建测试数据
        now = clock_now()
        for i in range(3):
            prediction = Prediction(
                prediction_id=f"pred_{uuid4().hex[:8]}",
                analysis_run_id=_make_analysis_run(test_db, now),
                published_at=now,
                symbol="BTCUSDT" if i % 2 == 0 else "ETHUSDT",
                market_type="SPOT",
                prediction_window_start=now,
                prediction_window_end=now + timedelta(hours=1),
                direction="UP" if i % 2 == 0 else "DOWN",
                confidence=Decimal("0.75"),
                reference_price=Decimal("42000"),
                reference_price_at=now,
                expiry_at=now + timedelta(hours=1),
                is_expired=False,
                evaluation_status="PENDING",
                created_at=now,
                updated_at=now,
            )
            test_db.add(prediction)
        test_db.commit()

        response = client.get("/api/v1/predictions?limit=10")
        assert response.status_code == 200
        data = response.json()
        assert "data" in data
        assert "total" in data["data"]
        assert data["data"]["total"] >= 3
        logger.info("✅ Predictions list test passed")

    def test_predictions_filter_by_symbol(self, test_db: Session, client: TestClient):
        """测试按 symbol 筛选"""
        logger.info("Testing predictions filter by symbol...")

        response = client.get("/api/v1/predictions?symbol=BTCUSDT")
        assert response.status_code == 200
        data = response.json()
        # 验证过滤工作
        for item in data["data"]["items"]:
            assert item["symbol"] == "BTCUSDT"
        logger.info("✅ Symbol filter test passed")


class TestAnomalyEndpoints:
    """异动事件路由测试"""

    def test_anomalies_list(self, test_db: Session, client: TestClient):
        """测试 GET /api/v1/anomalies"""
        logger.info("Testing GET /api/v1/anomalies...")

        # 创建测试数据
        now = clock_now()
        for i in range(2):
            _ensure_anomaly_rule(test_db, f"RULE_{i}", now)
            anomaly = AnomalyEvent(
                anomaly_event_id=f"anom_{uuid4().hex[:8]}",
                detected_at=now,
                symbol="BTCUSDT",
                market_type="SPOT",
                rule_id=f"RULE_{i}",
                rule_version="v1",
                severity="WARN" if i % 2 == 0 else "CRITICAL",
                window_start=now,
                window_end=now + timedelta(minutes=15),
                metrics={"value": 5.5},
                threshold={"value": 5.0},
                cooldown_key=f"RULE_{i}:BTCUSDT",
                fingerprint=f"fp_{uuid4().hex[:12]}_{i}",
            )
            test_db.add(anomaly)
        test_db.commit()

        response = client.get("/api/v1/anomalies")
        assert response.status_code == 200
        data = response.json()
        assert "data" in data
        assert data["data"]["total"] >= 2
        logger.info("✅ Anomalies list test passed")


class TestJobRunEndpoints:
    """任务运行路由测试"""

    def test_job_runs_list(self, test_db: Session, client: TestClient):
        """测试 GET /api/v1/jobs/runs"""
        logger.info("Testing GET /api/v1/jobs/runs...")

        # 创建测试数据
        now = clock_now()
        _ensure_scheduled_job(test_db, "test_job", now)
        for i in range(2):
            job_run = JobRun(
                job_run_id=f"jobrun_{uuid4().hex[:8]}",
                job_id="test_job",
                idempotency_key=f"idem_{uuid4().hex[:12]}",
                scheduled_at=now,
                status="SUCCESS" if i % 2 == 0 else "FAILED",
                started_at=now,
                finished_at=now + timedelta(seconds=10),
            )
            test_db.add(job_run)
        test_db.commit()

        response = client.get("/api/v1/jobs/runs")
        assert response.status_code == 200
        data = response.json()
        assert "data" in data
        assert data["data"]["total"] >= 2
        logger.info("✅ Job runs list test passed")


class TestNotificationEndpoints:
    """通知投递路由测试"""

    def test_deliveries_list(self, test_db: Session, client: TestClient):
        """测试 GET /api/v1/notifications/deliveries"""
        logger.info("Testing GET /api/v1/notifications/deliveries...")

        # 创建测试数据
        now = clock_now()
        for i in range(2):
            event = NotificationEvent(
                notification_event_id=f"notif_{uuid4().hex[:8]}",
                created_at=now,
                event_type="ANOMALY",
                severity="WARN" if i % 2 == 0 else "CRITICAL",
                push_mode="async",
                fingerprint=f"fp_{i}",
                revision=0,
                channel="feishu",
                rendered_type="markdown",
                recipient_summary="All",
                payload_digest="abc123",
                payload_bytes=100,
                delivery_status="SUCCESS" if i % 2 == 0 else "FAILED",
            )
            test_db.add(event)
        test_db.commit()

        response = client.get("/api/v1/notifications/deliveries")
        assert response.status_code == 200
        data = response.json()
        assert "data" in data
        assert data["data"]["total"] >= 2
        logger.info("✅ Deliveries list test passed")


class TestAgentEndpoints:
    """Agent 信息路由测试"""

    def test_agents_list(self, test_db: Session, client: TestClient):
        """测试 GET /api/v1/agents"""
        logger.info("Testing GET /api/v1/agents...")

        # 创建测试数据
        now = clock_now()
        for i in range(2):
            run = AgentRun(
                run_id=f"agent_run_{uuid4().hex[:8]}",
                analysis_id=f"analysis_{i}",
                agent_name="master",
                agent_version="1.0.0",
                model_id="gpt-4",
                prompt_version="v1",
                market_snapshot_id="snap_123",
                as_of=now,
                time_horizon="1h",
                status="SUCCESS",
                started_at=now,
                finished_at=now + timedelta(seconds=5),
                duration_ms=5000,
                input_ref=f"input_{uuid4().hex[:8]}",
            )
            test_db.add(run)
        test_db.commit()

        response = client.get("/api/v1/agents")
        assert response.status_code == 200
        data = response.json()
        assert "data" in data
        assert len(data["data"]["items"]) >= 1
        # 验证 Agent 统计信息
        for agent in data["data"]["items"]:
            assert "agent_name" in agent
            assert "total_runs" in agent
            assert "success_rate" in agent
        logger.info("✅ Agents list test passed")


if __name__ == "__main__":
    # 本地测试（开发用）
    pytest.main([__file__, "-v", "-s"])
