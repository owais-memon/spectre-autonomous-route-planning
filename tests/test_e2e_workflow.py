"""
End-to-End Workflow Test for the Spectre Complex-Env Multi-Agent System.

Tests the file-based queue workflow:
  Master (creates task) -> Slave (executes) -> Verifier (verifies) -> Scoring (scores)

Run with:
    python tests/test_e2e_workflow.py
"""

import os
import sys
import json
import shutil
import tempfile
import uuid
from datetime import datetime

# Ensure project root is in path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from spectre.common.schemas import Task, TaskStatus, TaskPriority
from spectre.slave.simple_worker import SlaveAgent
from spectre.verifier.reviewer import VerifierAgent, VerifyStatus
from spectre.scoring.static_analyzer import StaticAnalyzer


def make_task(task_id: str, data_dir: str) -> str:
    """Create a task JSON file in the queue directory."""
    queue_dir = os.path.join(data_dir, "tasks", "queue")
    os.makedirs(queue_dir, exist_ok=True)

    task = Task(
        task_id=task_id,
        trace_id=f"trace-{uuid.uuid4().hex[:8]}",
        project="spectre-ai",
        module="route-planner",
        domain="planning",
        type="feature",
        priority=TaskPriority.P1,
        description="Implement A* route planning algorithm",
        estimated_time_seconds=3600,
        complexity_score=15,
        base_branch="main",
        acceptance_criteria=["unit_pass", "coverage>=80"],
    )

    file_path = os.path.join(queue_dir, f"{task_id}.json")
    with open(file_path, "w") as f:
        f.write(task.model_dump_json(indent=2))

    return file_path


def test_slave_executes_task(data_dir: str):
    """Test that the Slave Agent picks up and executes a task."""
    print("\n[1/4] Testing Slave Agent task execution...")

    task_id = f"T-{uuid.uuid4().hex[:8]}"
    make_task(task_id, data_dir)

    slave = SlaveAgent(worker_id="test-worker-001", data_dir=data_dir)
    result = slave.fetch_task()

    assert result is not None, "Slave should have fetched a task"
    task, file_path = result
    assert task.task_id == task_id, f"Expected {task_id}, got {task.task_id}"
    assert task.status == TaskStatus.ASSIGNED

    slave.execute_task(task, file_path)

    # After execution, task should be in verification dir
    verification_dir = os.path.join(data_dir, "tasks", "verification")
    verification_files = os.listdir(verification_dir) if os.path.exists(verification_dir) else []
    assert len(verification_files) > 0, "Task should be in verification queue after execution"

    print(f"  [OK] Slave executed task {task_id} -> artifact published -> moved to verification queue")
    return task_id, verification_dir


def test_verifier_processes_task(task_id: str, verification_dir: str, data_dir: str):
    """Test that the Verifier Agent processes a task from the verification queue."""
    print("\n[2/4] Testing Verifier Agent task processing...")

    verifier = VerifierAgent(data_dir=data_dir)
    completed_dir = os.path.join(data_dir, "tasks", "completed")
    os.makedirs(completed_dir, exist_ok=True)

    file_path = verifier.fetch_submission()
    assert file_path is not None, "Verifier should find a submission"

    verifier.verify_task(file_path)

    completed_files = os.listdir(completed_dir) if os.path.exists(completed_dir) else []
    assert len(completed_files) > 0, "Task should be moved to completed after verification"

    # Read the completed task to check result
    completed_file = os.path.join(completed_dir, f"{task_id}.json")
    assert os.path.exists(completed_file), f"Completed file {completed_file} not found"

    with open(completed_file, "r") as f:
        task_data = json.load(f)

    assert task_data.get("verification_result") is not None, "Verification result should be set"
    print(f"  [OK] Verifier processed task {task_id} -> status: {task_data['status']}")
    return task_data


def test_static_analyzer(artifact_path: str):
    """Test that the Static Analyzer can analyze the artifact."""
    print("\n[3/4] Testing Static Analyzer on artifact...")

    analyzer = StaticAnalyzer()
    target = os.path.dirname(artifact_path) if os.path.isfile(artifact_path) else artifact_path
    metrics = analyzer.analyze(target)

    assert "loc" in metrics, "Metrics should include LOC"
    assert "cyclomatic_complexity_avg" in metrics, "Metrics should include cyclomatic complexity"
    assert "maintainability_index_avg" in metrics, "Metrics should include maintainability index"

    print(f"  [OK] Static analysis complete: LOC={metrics['loc']}, "
          f"CC_avg={metrics['cyclomatic_complexity_avg']:.2f}, "
          f"MI_avg={metrics['maintainability_index_avg']:.2f}")
    return metrics


def test_verifier_direct_lint_and_test():
    """Test the VerifierAgent directly with lint failure and success cases."""
    print("\n[4/4] Testing VerifierAgent lint + unit test integration...")

    agent = VerifierAgent()

    # --- Case 1: Lint failure ---
    bad_file = "tmp_bad_code.py"
    with open(bad_file, "w") as f:
        f.write("def foo()\n    print('syntax error')\n")
    try:
        report = agent.verify_artifact(bad_file, task_id="T-test-lint", trace_id="trace-test-lint")
        assert report.status == VerifyStatus.FAILED, "Bad code should fail verification"
        print("  [OK] Lint failure correctly detected")
    finally:
        if os.path.exists(bad_file):
            os.remove(bad_file)

    # --- Case 2: Good code + passing tests ---
    good_file = "tmp_good_code.py"
    test_file = "tmp_test_good_code.py"
    with open(good_file, "w") as f:
        f.write('def add(a, b):\n    """Add two numbers."""\n    return a + b\n')
    with open(test_file, "w") as f:
        f.write("from tmp_good_code import add\n\ndef test_add():\n    assert add(2, 3) == 5\n")
    try:
        report = agent.verify_artifact(good_file, task_id="T-test-success", trace_id="trace-test-success", test_path=test_file)

        assert report.status == VerifyStatus.PASSED, f"Good code should pass. Logs: {report.logs}"
        print("  [OK] Good code + passing tests correctly verified")
    finally:
        for f in [good_file, test_file]:
            if os.path.exists(f):
                os.remove(f)



def test_improvement_agent():
    """Test that the Improvement Agent generates tasks for low scores."""
    print("\n[5/5] Testing Improvement Agent (Mocked)...")
    
    from spectre.improvement.main import generate_improvements
    from spectre.common.schemas import Scorecard, Recommendation
    from unittest.mock import MagicMock, AsyncMock, patch
    import asyncio

    # Create a scorecard with low score
    scorecard = Scorecard(
        task_id="T-low-score",
        trace_id="trace-low-score",
        score_overall=65.0,
        metrics={},
        recommendations=[
            Recommendation(module="route-planner", priority="high", desc="Refactor monolithic class")
        ]
    )

    # Mock httpx.AsyncClient
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = [{"task_id": "T-remediate-001"}]
    
    mock_client = AsyncMock()
    mock_client.post.return_value = mock_response
    mock_client.__aenter__.return_value = mock_client
    mock_client.__aexit__.return_value = None

    with patch("httpx.AsyncClient", return_value=mock_client):
        result = asyncio.run(generate_improvements(scorecard))

    assert result["status"] == "tasks_generated"
    assert result["tasks_created"] == 1
    assert "T-remediate-001" in result["task_ids"]
    
    print("  [OK] Improvement Agent generated remediation task for low score")


def main():
    print("=" * 60)
    print("  Spectre Complex-Env E2E Workflow Test")
    print("=" * 60)

    # Use a temporary data directory for isolation
    data_dir = tempfile.mkdtemp(prefix="spectre_e2e_")
    print(f"\\nUsing temp data dir: {data_dir}")

    try:
        # Step 1: Slave executes task
        task_id, verification_dir = test_slave_executes_task(data_dir)

        # Step 2: Verifier processes task
        task_data = test_verifier_processes_task(task_id, verification_dir, data_dir)

        # Step 3: Static analysis on registry artifact
        registry_dir = os.path.join(data_dir, "registry")
        if os.path.exists(registry_dir):
            artifacts = [os.path.join(registry_dir, f) for f in os.listdir(registry_dir) if f.endswith(".py")]
            if artifacts:
                test_static_analyzer(artifacts[0])
            else:
                print("\\n[3/4] No artifacts in registry, skipping static analysis.")
        else:
            print("\\n[3/4] Registry dir not found, skipping static analysis.")

        # Step 4: Direct verifier lint + test
        test_verifier_direct_lint_and_test()
        
        # Step 5: Improvement Agent
        test_improvement_agent()

        print("\\n" + "=" * 60)
        print("  ALL E2E TESTS PASSED")
        print("=" * 60)

    except AssertionError as e:
        print(f"\\n  TEST FAILED: {e}")
        sys.exit(1)
    finally:
        shutil.rmtree(data_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
