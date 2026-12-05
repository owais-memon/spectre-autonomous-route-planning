#!/usr/bin/env python3
"""
End-to-End Integration Test for Spectre Multi-Agent System.

This script simulates the full task lifecycle:
  Master creates task → Slave picks up → Slave submits → Verifier verifies
  → Master receives result → Scoring scores → Improvement generates tasks (if needed)

Usage:
    python scripts/e2e_test.py [--master-url http://localhost:8000]
"""
import argparse
import json
import time
import sys
import httpx

DEFAULT_MASTER = "http://localhost:8000"
DEFAULT_VERIFIER = "http://localhost:8001"
DEFAULT_SCORING = "http://localhost:8002"
DEFAULT_IMPROVEMENT = "http://localhost:8003"

TASK_PAYLOAD = {
    "project": "spectre-ai",
    "module": "route-planning",
    "domain": "autonomous-navigation",
    "type": "feature",
    "priority": "P1",
    "estimated_time_seconds": 3600,
    "complexity_score": 15,
    "base_branch": "main_copy_20260218",
    "acceptance_criteria": ["unit_pass", "coverage>=80", "perf_95th<=200ms"],
    "env": {"python": "3.11", "gpu": False}
}


def wait_for_status(client: httpx.Client, master_url: str, task_id: str,
                    target_statuses: list, timeout: int = 60) -> dict:
    """Polls task status until it reaches one of the target statuses or times out."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        resp = client.get(f"{master_url}/tasks/{task_id}")
        if resp.status_code == 200:
            data = resp.json()
            status = data.get("status")
            print(f"  [poll] task={task_id} status={status}")
            if status in target_statuses:
                return data
        time.sleep(3)
    raise TimeoutError(f"Task {task_id} did not reach {target_statuses} within {timeout}s")


def check_health(client: httpx.Client, url: str, service: str) -> bool:
    try:
        resp = client.get(f"{url}/health", timeout=5)
        if resp.status_code == 200:
            print(f"  ✓ {service} is healthy")
            return True
    except Exception as e:
        print(f"  ✗ {service} health check failed: {e}")
    return False


def run_e2e_test(master_url: str, verifier_url: str, scoring_url: str, improvement_url: str):
    print("=" * 60)
    print("Spectre Multi-Agent E2E Integration Test")
    print("=" * 60)

    with httpx.Client(timeout=30.0) as client:
        # --- Step 0: Health checks ---
        print("\n[Step 0] Health checks...")
        services = [
            (master_url, "Master Agent"),
            (verifier_url, "Verifier Agent"),
            (scoring_url, "Scoring Agent"),
            (improvement_url, "Improvement Agent"),
        ]
        all_healthy = all(check_health(client, url, name) for url, name in services)
        if not all_healthy:
            print("\n⚠ Some services are not healthy. Proceeding anyway (some may be optional).")

        # --- Step 1: Create task via Master ---
        print("\n[Step 1] Creating task via Master Agent...")
        resp = client.post(f"{master_url}/tasks", json=TASK_PAYLOAD)
        resp.raise_for_status()
        tasks = resp.json()
        print(f"  Created {len(tasks)} task(s):")
        for t in tasks:
            print(f"    task_id={t['task_id']} status={t.get('status', 'N/A')}")

        task_id = tasks[0]["task_id"]
        trace_id = tasks[0]["trace_id"]
        print(f"  Using task_id={task_id}, trace_id={trace_id}")

        # --- Step 2: Simulate Slave submission (if Slave is not running) ---
        print("\n[Step 2] Simulating Slave submission...")
        import os
        artifact_dir = "data/artifacts"
        os.makedirs(artifact_dir, exist_ok=True)
        artifact_path = f"{artifact_dir}/{task_id}.py"
        with open(artifact_path, "w") as f:
            f.write(
                f'"""Artifact for {task_id}"""\n\n'
                f"def main():\n    print('route-planning module')\n\n"
                f"if __name__ == '__main__':\n    main()\n"
            )

        submission = {
            "trace_id": trace_id,
            "task_id": task_id,
            "status": "submitted",
            "artifact_ref": artifact_path,
            "branch": f"feature/{task_id}",
            "unit_test": {"passed": 10, "failed": 0, "coverage": 87.5},
            "static_analysis": {"issues": 0, "max_severity": "low"},
            "notes": "E2E test submission"
        }
        resp = client.post(f"{master_url}/tasks/{task_id}/submit", json=submission)
        resp.raise_for_status()
        print(f"  Submission accepted: {resp.json()}")

        # --- Step 3: Wait for verification ---
        print("\n[Step 3] Waiting for verification...")
        try:
            data = wait_for_status(
                client, master_url, task_id,
                ["verified_merged", "verified_fail", "scored", "accepted", "improvement_needed"],
                timeout=90
            )
            print(f"  Verification complete. Status: {data.get('status')}")
        except TimeoutError as e:
            print(f"  ⚠ {e}")

        # --- Step 4: Direct Verifier test ---
        print("\n[Step 4] Direct Verifier test...")
        verify_req = {
            "task_id": task_id,
            "trace_id": trace_id,
            "artifact_path": artifact_path,
            "artifact_ref": artifact_path,
            "tests": ["lint", "unit"],
            "budget": {"cpu_hours": 1, "memory_gb": 4}
        }
        try:
            resp = client.post(f"{verifier_url}/verify", json=verify_req)
            resp.raise_for_status()
            print(f"  Verifier response: {resp.json()}")
        except Exception as e:
            print(f"  ⚠ Verifier direct call failed: {e}")

        # --- Step 5: Direct Scoring test ---
        print("\n[Step 5] Direct Scoring test...")
        scoring_req = {
            "trace_id": trace_id,
            "project": "spectre-ai",
            "commit": f"{task_id}@latest",
            "scoring_spec": ["latency_95", "loc", "cyclomatic", "coverage"]
        }
        try:
            resp = client.post(f"{scoring_url}/score", json=scoring_req)
            resp.raise_for_status()
            scorecard = resp.json()
            print(f"  Scorecard: overall={scorecard['score_overall']}")
            print(f"  Metrics: {json.dumps(scorecard['metrics'], indent=4)}")
            print(f"  Recommendations: {len(scorecard.get('recommendations', []))}")
        except Exception as e:
            print(f"  ⚠ Scoring direct call failed: {e}")
            scorecard = None

        # --- Step 6: Improvement Agent test (if score < 70) ---
        if scorecard and scorecard["score_overall"] < 70:
            print("\n[Step 6] Score < 70 — Testing Improvement Agent...")
            try:
                resp = client.post(f"{improvement_url}/generate-improvements", json=scorecard)
                resp.raise_for_status()
                print(f"  Improvement response: {resp.json()}")
            except Exception as e:
                print(f"  ⚠ Improvement Agent call failed: {e}")
        else:
            print(f"\n[Step 6] Score >= 70 — No improvement needed.")

        # --- Final status ---
        print("\n[Final] Task status:")
        try:
            resp = client.get(f"{master_url}/tasks/{task_id}")
            print(f"  {resp.json()}")
        except Exception as e:
            print(f"  ⚠ Could not fetch final status: {e}")

    print("\n" + "=" * 60)
    print("E2E Test Complete")
    print("=" * 60)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Spectre E2E Integration Test")
    parser.add_argument("--master-url", default=DEFAULT_MASTER)
    parser.add_argument("--verifier-url", default=DEFAULT_VERIFIER)
    parser.add_argument("--scoring-url", default=DEFAULT_SCORING)
    parser.add_argument("--improvement-url", default=DEFAULT_IMPROVEMENT)
    args = parser.parse_args()

    try:
        run_e2e_test(args.master_url, args.verifier_url, args.scoring_url, args.improvement_url)
    except Exception as e:
        print(f"\n✗ E2E test failed: {e}")
        sys.exit(1)
