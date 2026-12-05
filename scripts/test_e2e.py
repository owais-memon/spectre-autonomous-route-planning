"""
End-to-End Integration Test
===========================
Tests the full Master → Slave → Verifier → Scoring workflow
using the file-based queue (no RabbitMQ required).

Run from project root:
    python scripts/test_e2e.py
"""

import os
import sys
import glob
import json
import shutil
import time

# Ensure project root is in path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from spectre.master.orchestrator import MasterAgent
from spectre.slave.file_worker import FileSlaveAgent as SlaveAgent
from spectre.verifier.reviewer import VerifierAgent
from spectre.scoring.static_analyzer import StaticAnalyzer


# -----------------------------------------------------------------------
# Helpers
# -----------------------------------------------------------------------

def reset_data():
    if os.path.exists("data/tasks"):
        shutil.rmtree("data/tasks")
    if os.path.exists("data/artifacts"):
        shutil.rmtree("data/artifacts")
    for d in ["data/tasks/queue", "data/tasks/processing",
              "data/tasks/verification", "data/tasks/completed"]:
        os.makedirs(d, exist_ok=True)


def count_files(directory: str) -> int:
    return len(glob.glob(os.path.join(directory, "*.json")))


def assert_eq(label: str, expected, actual):
    if expected != actual:
        raise AssertionError(f"FAIL [{label}]: expected {expected!r}, got {actual!r}")
    print(f"  [PASS] {label}")


# -----------------------------------------------------------------------
# Test
# -----------------------------------------------------------------------

def run_e2e_test():
    print("=" * 60)
    print("Spectre End-to-End Integration Test")
    print("=" * 60)

    reset_data()
    master = MasterAgent()
    slave = SlaveAgent("e2e-worker-01")
    verifier = VerifierAgent()
    analyzer = StaticAnalyzer()

    # ------------------------------------------------------------------
    # Step 1: Master creates tasks
    # ------------------------------------------------------------------
    print("\n[Step 1] Master creates tasks...")
    t1 = master.create_task("planning", "route-planning", "Implement A* search", priority="high")
    t2 = master.create_task("risk_engine", "risk", "Implement dynamic risk update", priority="medium")

    assert_eq("2 tasks in queue", 2, count_files("data/tasks/queue"))

    # ------------------------------------------------------------------
    # Step 2: Slave picks up and executes tasks
    # ------------------------------------------------------------------
    print("\n[Step 2] Slave processes tasks...")
    for _ in range(2):
        result = slave.fetch_task()
        assert result is not None, "FAIL: Slave could not fetch task"
        task, path = result
        slave.execute_task(task, path)

    assert_eq("0 tasks in queue", 0, count_files("data/tasks/queue"))
    assert_eq("2 tasks in verification", 2, count_files("data/tasks/verification"))

    # ------------------------------------------------------------------
    # Step 3: Verifier processes submissions
    # ------------------------------------------------------------------
    print("\n[Step 3] Verifier processes submissions...")
    for _ in range(2):
        vpath = verifier.fetch_submission()
        assert vpath is not None, "FAIL: Verifier could not fetch submission"
        verifier.verify_task(vpath)

    assert_eq("0 tasks in verification", 0, count_files("data/tasks/verification"))
    assert_eq("2 tasks in completed", 2, count_files("data/tasks/completed"))

    # ------------------------------------------------------------------
    # Step 4: Inspect completed tasks
    # ------------------------------------------------------------------
    print("\n[Step 4] Inspecting completed tasks...")
    completed_files = glob.glob("data/tasks/completed/*.json")
    for cf in completed_files:
        with open(cf) as f:
            data = json.load(f)
        print(f"  Task {data['task_id']}: status={data['status']}, "
              f"artifact={data.get('artifact_path', 'N/A')}")

    # ------------------------------------------------------------------
    # Step 5: Static analysis on generated artifacts
    # ------------------------------------------------------------------
    print("\n[Step 5] Static analysis on artifacts...")
    artifact_files = glob.glob("data/artifacts/*.py")
    if artifact_files:
        metrics = analyzer.analyze("data/artifacts")
        print(f"  LOC: {metrics.get('loc', 'N/A')}")
        print(f"  Avg Complexity: {metrics.get('cyclomatic_complexity_avg', 'N/A')}")
        print(f"  Avg MI: {metrics.get('maintainability_index_avg', 'N/A')}")
    else:
        print("  No artifacts found for analysis.")

    # ------------------------------------------------------------------
    # Done
    # ------------------------------------------------------------------
    print("\n" + "=" * 60)
    print("End-to-End Integration Test: PASSED")
    print("=" * 60)


if __name__ == "__main__":
    run_e2e_test()
