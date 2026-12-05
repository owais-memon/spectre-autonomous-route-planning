
import pytest
from fastapi.testclient import TestClient
from unittest.mock import AsyncMock, patch, MagicMock

# Import apps
from spectre.master.main import app as master_app
from spectre.verifier.main import app as verifier_app
from spectre.scoring.main import app as scoring_app
# Slave app is minimal, mostly consumer, but we can check health
from spectre.slave.main import app as slave_app

# Schema imports
from spectre.common.schemas import (
    TaskCreateRequest, TaskStatus, TaskSubmission, VerifyRequest, VerifyResult, VerifyStatus,
    ScoringRequest, Scorecard
)

# Mock QueueManager prevents RabbitMQ connection attempt
@pytest.fixture(autouse=True)
def mock_queue_manager():
    with patch("spectre.master.main.queue_manager") as mock_qm:
        mock_qm.connect = AsyncMock()
        mock_qm.publish_task = AsyncMock()
        mock_qm.close = AsyncMock()
        yield mock_qm

@pytest.fixture(autouse=True)
def mock_db():
    with patch("spectre.master.main.db") as mock_db_instance:
        mock_db_instance.init_db = AsyncMock()
        mock_db_instance.create_task = AsyncMock()
        mock_db_instance.get_task = AsyncMock()
        mock_db_instance.update_task_status = AsyncMock()
        mock_db_instance.list_tasks = AsyncMock(return_value=[])
        
        # Configure return values for get_task to simulate existing tasks
        async def get_task_side_effect(task_id):
            if task_id == "T-123":
                 # Return a mock task object similar to what DB would return
                 from spectre.common.schemas import Task, TaskStatus
                 return Task(
                     task_id="T-123", trace_id="trace-123", project="spectre", 
                     module="testing", domain="test", type="feature", priority="low",
                     status=TaskStatus.ASSIGNED, created_at="now", updated_at="now"
                 )
            # Default mock for create_task flow
            from spectre.common.schemas import Task, TaskStatus
            return Task(
                 task_id=task_id, trace_id="trace-mock", project="spectre", 
                 module="api-test", domain="testing", type="feature", priority="high",
                 status=TaskStatus.ASSIGNED, created_at="now", updated_at="now"
            )
        
        mock_db_instance.get_task.side_effect = get_task_side_effect
        yield mock_db_instance

@pytest.fixture(autouse=True)
def mock_external_services():
    # Mock HTTP calls from Master to Verifier/Scoring/Improvement
    with patch("httpx.AsyncClient.post") as mock_post:
        mock_post.return_value.status_code = 200
        mock_post.return_value.json.return_value = {}
        yield mock_post

def test_master_flow():
    client = TestClient(master_app)
    
    # 1. Health Check
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"

    # 2. Create Task
    payload = {
        "project": "spectre",
        "module": "api-test",
        "domain": "testing",
        "type": "feature",
        "priority": "high",
        "estimated_time_seconds": 3600,
        "complexity_score": 10,
        "base_branch": "main",
        "acceptance_criteria": ["pass"],
        "env": {"python": "3.10"}
    }
    res = client.post("/tasks", json=payload)
    assert res.status_code == 200
    tasks = res.json()
    assert len(tasks) == 1
    task_id = tasks[0]["task_id"]
    assert tasks[0]["status"] == TaskStatus.CREATED

    # 3. Submit Task (Slave -> Master)
    submission = {
        "trace_id": tasks[0]["trace_id"],
        "task_id": task_id,
        "status": TaskStatus.SUBMITTED,
        "artifact_ref": "registry://test/artifact",
        "artifact_path": "/tmp/artifact.py",
        "branch": "feature/test",
        "unit_test": {"passed": 1, "failed": 0, "coverage": 100.0},
        "static_analysis": {"issues": 0, "max_severity": "none"}
    }
    res = client.post(f"/tasks/{task_id}/submit", json=submission)
    assert res.status_code == 200
    assert res.json()["status"] == "received"

def test_verifier_flow():
    client = TestClient(verifier_app)
    
    # 1. Health
    res = client.get("/health")
    assert res.status_code == 200

    # 2. Verify (Trigger background)
    # Mocking verify_artifact and post_result
    with patch("spectre.verifier.main.agent") as mock_agent:
        mock_agent.verify_artifact.return_value = MagicMock(status=VerifyStatus.PASSED)
        mock_agent.post_result_to_master.return_value = None
        
        req = {
            "task_id": "T-123",
            "trace_id": "trace-123",
            "artifact_ref": "reg://ref",
            "tests": ["lint"],
            "budget": {}
        }
        res = client.post("/verify", json=req)
        assert res.status_code == 200
        assert res.json()["status"] == "verification_started"

def test_scoring_flow():
    client = TestClient(scoring_app)
    
    # 1. Health
    res = client.get("/health")
    assert res.status_code == 200

    # 2. Score
    # Mocking static analyzer
    with patch("spectre.scoring.main.static_analyzer.analyze") as mock_sa:
        mock_sa.return_value = {"loc": 100, "cyclomatic_complexity_avg": 5, "maintainability_index_avg": 80}
        
        req = {
            "trace_id": "trace-123",
            "project": "spectre",
            "commit": "T-123@latest",
            "scoring_spec": []
        }
        res = client.post("/score", json=req)
        assert res.status_code == 200
        scorecard = res.json()
        assert scorecard["score_overall"] > 0
        assert scorecard["metrics"]["loc_score"] > 0
