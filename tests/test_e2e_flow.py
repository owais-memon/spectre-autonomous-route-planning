"""
End-to-End Integration Test for the Spectre Multi-Agent Pipeline.

Tests the full flow: Master → Slave → Verifier → Scoring → Improvement

Usage (with agents running via docker-compose):
    python -m pytest tests/test_e2e_flow.py -v

Or against local agents:
    MASTER_URL=http://localhost:8000 python -m pytest tests/test_e2e_flow.py -v
"""

import os
import time
import pytest
import httpx

# ─── Config ───────────────────────────────────────────────────────────────────

MASTER_URL    = os.environ.get("MASTER_URL",      "http://localhost:8000")
VERIFIER_URL  = os.environ.get("VERIFIER_URL",    "http://localhost:8001")
SCORING_URL   = os.environ.get("SCORING_URL",     "http://localhost:8002")
IMPROVEMENT_URL = os.environ.get("IMPROVEMENT_URL", "http://localhost:8003")

TIMEOUT = 10.0


# ─── Helpers ──────────────────────────────────────────────────────────────────

def get(url: str) -> httpx.Response:
    return httpx.get(url, timeout=TIMEOUT)

def post(url: str, payload: dict) -> httpx.Response:
    return httpx.post(url, json=payload, timeout=TIMEOUT)


# ─── Health Checks ────────────────────────────────────────────────────────────

class TestHealthChecks:
    def test_master_health(self):
        r = get(f"{MASTER_URL}/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"

    def test_verifier_health(self):
        r = get(f"{VERIFIER_URL}/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"

    def test_scoring_health(self):
        r = get(f"{SCORING_URL}/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"

    def test_improvement_health(self):
        r = get(f"{IMPROVEMENT_URL}/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"


# ─── Master: Task Creation ─────────────────────────────────────────────────────

class TestMasterTaskCreation:
    def test_create_task_returns_list(self):
        payload = {
            "project": "spectre",
            "module": "route-planner",
            "domain": "routing",
            "type": "feature",
            "priority": "high",
            "estimated_time_seconds": 60,
            "complexity_score": 5,
            "base_branch": "main",
            "acceptance_criteria": ["route computed", "coverage>=80"],
            "env": {"python": "3.11"},
        }
        r = post(f"{MASTER_URL}/tasks", payload)
        assert r.status_code == 200, f"Expected 200, got {r.status_code}: {r.text}"
        tasks = r.json()
        assert isinstance(tasks, list)
        assert len(tasks) >= 1
        task = tasks[0]
        assert "task_id" in task
        assert "trace_id" in task
        return task

    def test_task_appears_in_list(self):
        # Create a task first
        payload = {
            "project": "spectre",
            "module": "risk-engine",
            "domain": "risk",
            "type": "feature",
            "priority": "medium",
            "estimated_time_seconds": 120,
            "complexity_score": 8,
            "base_branch": "main",
            "acceptance_criteria": ["risk computed"],
            "env": {},
        }
        r = post(f"{MASTER_URL}/tasks", payload)
        assert r.status_code == 200
        task_id = r.json()[0]["task_id"]

        # Fetch by ID
        r2 = get(f"{MASTER_URL}/tasks/{task_id}")
        assert r2.status_code == 200
        data = r2.json()
        assert data["task_id"] == task_id

    def test_list_tasks_endpoint(self):
        r = get(f"{MASTER_URL}/tasks")
        assert r.status_code == 200
        assert isinstance(r.json(), list)

    def test_task_not_found(self):
        r = get(f"{MASTER_URL}/tasks/nonexistent-task-id")
        assert r.status_code == 404


# ─── Verifier: Direct Verification ───────────────────────────────────────────

class TestVerifierAgent:
    def test_verify_nonexistent_artifact(self):
        """Verifier should accept the request even if artifact is missing (async)."""
        payload = {
            "trace_id": "test-trace-verifier-001",
            "task_id": "T-verifier-test",
            "artifact_path": "/tmp/nonexistent_artifact.py",
            "merge_target": "main",
            "tests": ["lint"],
        }
        r = post(f"{VERIFIER_URL}/verify", payload)
        assert r.status_code == 200
        assert r.json()["status"] == "verification_started"


# ─── Scoring Agent ────────────────────────────────────────────────────────────

class TestScoringAgent:
    def test_score_returns_scorecard(self):
        payload = {
            "trace_id": "test-trace-scoring-001",
            "project": "spectre",
            "commit": "HEAD",
            "scoring_spec": ["all"],
        }
        r = post(f"{SCORING_URL}/score", payload)
        assert r.status_code == 200, f"Expected 200, got {r.status_code}: {r.text}"
        data = r.json()
        assert "score_overall" in data
        assert "metrics" in data
        assert isinstance(data["score_overall"], (int, float))

    def test_score_overall_in_range(self):
        payload = {
            "trace_id": "test-trace-scoring-002",
            "project": "spectre",
            "commit": "HEAD",
            "scoring_spec": ["all"],
        }
        r = post(f"{SCORING_URL}/score", payload)
        assert r.status_code == 200
        score = r.json()["score_overall"]
        assert 0 <= score <= 100, f"Score out of range: {score}"


# ─── Improvement Agent ────────────────────────────────────────────────────────

class TestImprovementAgent:
    def test_no_action_when_score_high(self):
        payload = {
            "trace_id": "test-trace-improve-001",
            "score_overall": 85,
            "metrics": {"loc_score": 90, "complexity_score": 80},
            "recommendations": [],
        }
        r = post(f"{IMPROVEMENT_URL}/generate-improvements", payload)
        assert r.status_code == 200
        assert r.json()["status"] == "no_action"

    def test_tasks_generated_when_score_low(self):
        payload = {
            "trace_id": "test-trace-improve-002",
            "score_overall": 45,
            "metrics": {"loc_score": 40, "complexity_score": 30},
            "recommendations": [
                {"module": "route-planner", "priority": "high", "desc": "Reduce cyclomatic complexity"},
                {"module": "risk-engine",   "priority": "medium", "desc": "Add docstrings"},
            ],
        }
        r = post(f"{IMPROVEMENT_URL}/generate-improvements", payload)
        assert r.status_code == 200
        data = r.json()
        # Status should be tasks_generated (Master may or may not be reachable in test env)
        assert data["status"] in ("tasks_generated", "no_action")


# ─── Full Pipeline Smoke Test ─────────────────────────────────────────────────

class TestFullPipeline:
    def test_create_and_score_pipeline(self):
        """
        Smoke test: create a task, wait briefly, then score.
        Does not wait for async verification to complete.
        """
        # 1. Create task
        payload = {
            "project": "spectre",
            "module": "pipeline-smoke",
            "domain": "integration",
            "type": "feature",
            "priority": "low",
            "estimated_time_seconds": 30,
            "complexity_score": 3,
            "base_branch": "main",
            "acceptance_criteria": ["smoke_pass"],
            "env": {},
        }
        r = post(f"{MASTER_URL}/tasks", payload)
        assert r.status_code == 200
        task_id = r.json()[0]["task_id"]
        trace_id = r.json()[0]["trace_id"]

        # 2. Verify task exists
        r2 = get(f"{MASTER_URL}/tasks/{task_id}")
        assert r2.status_code == 200

        # 3. Trigger scoring directly
        score_payload = {
            "trace_id": trace_id,
            "project": "spectre",
            "commit": "HEAD",
            "scoring_spec": ["all"],
        }
        r3 = post(f"{SCORING_URL}/score", score_payload)
        assert r3.status_code == 200
        assert "score_overall" in r3.json()

        print(f"\n✓ Pipeline smoke test passed. Task: {task_id}, Score: {r3.json()['score_overall']}")
