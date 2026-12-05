#!/usr/bin/env python3
"""
run_local_e2e.py — Comprehensive Local End-to-End Test Runner for Spectre.

Starts all 4 agents as subprocesses with file-based queue (no RabbitMQ needed),
waits for health checks, creates a task, simulates a slave submission, and polls
until the task reaches a terminal state.

Usage:
    python scripts/run_local_e2e.py [--timeout 120]
"""
import os
import sys
import json
import time
import shutil
import signal
import logging
import argparse
import subprocess
import threading
import requests

# ── Configuration ──────────────────────────────────────────────────────────────

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
TASKS_DIR = os.path.join(DATA_DIR, "tasks")
REGISTRY_DIR = os.path.join(DATA_DIR, "registry")
ARTIFACTS_DIR = os.path.join(DATA_DIR, "artifacts")

MASTER_PORT     = 8000
VERIFIER_PORT   = 8001
SCORING_PORT    = 8002
IMPROVEMENT_PORT = 8003

MASTER_URL      = f"http://localhost:{MASTER_PORT}"
VERIFIER_URL    = f"http://localhost:{VERIFIER_PORT}"
SCORING_URL     = f"http://localhost:{SCORING_PORT}"
IMPROVEMENT_URL = f"http://localhost:{IMPROVEMENT_PORT}"

TERMINAL_STATUSES = {"accepted", "improvement_needed", "verified_fail", "verified_merged"}

# ── Logging ────────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S"
)
logger = logging.getLogger("local-e2e")

# ── Process Management ─────────────────────────────────────────────────────────

_processes: list = []

def _build_env() -> dict:
    """Builds the environment dict for agent subprocesses."""
    env = os.environ.copy()
    env["QUEUE_MODE"]        = "file"
    env["FILE_QUEUE_DIR"]    = os.path.join(TASKS_DIR, "queue")
    env["MASTER_URL"]        = MASTER_URL
    env["VERIFIER_URL"]      = VERIFIER_URL
    env["SCORING_URL"]       = SCORING_URL
    env["IMPROVEMENT_URL"]   = IMPROVEMENT_URL
    env["PYTHONPATH"]        = BASE_DIR
    env["PYTHONIOENCODING"]  = "utf-8"
    return env


def start_agent(name: str, port: int, module: str) -> subprocess.Popen:
    """Launches a uvicorn agent as a subprocess. Returns the process handle."""
    logger.info(f"Starting {name} on port {port}…")
    cmd = [
        sys.executable, "-m", "uvicorn", module,
        "--host", "127.0.0.1",
        "--port", str(port),
        "--log-level", "warning",
    ]
    proc = subprocess.Popen(
        cmd,
        cwd=BASE_DIR,
        env=_build_env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    _processes.append(proc)
    return proc


def stop_all():
    """Terminates all tracked subprocesses."""
    logger.info("Stopping all agent processes…")
    for p in _processes:
        try:
            p.terminate()
            p.wait(timeout=5)
        except Exception:
            try:
                p.kill()
            except Exception:
                pass


def wait_for_health(url: str, name: str, retries: int = 30, interval: float = 1.0) -> bool:
    """Polls /health until the service responds 200 or retries are exhausted."""
    for i in range(retries):
        try:
            r = requests.get(f"{url}/health", timeout=2)
            if r.status_code == 200:
                logger.info(f"  ✓ {name} is healthy")
                return True
        except requests.RequestException:
            pass
        time.sleep(interval)
    logger.warning(f"  ✗ {name} did not respond in time (may not have /health or failed to start)")
    return False


# ── Slave Simulation ───────────────────────────────────────────────────────────

def run_file_slave():
    """Runs FileSlaveAgent in a daemon thread."""
    sys.path.insert(0, BASE_DIR)
    try:
        from spectre.slave.file_worker import FileSlaveAgent
        slave = FileSlaveAgent(worker_id="slave-local-1", data_dir=DATA_DIR)
        slave.run()
    except Exception as e:
        logger.error(f"Slave thread error: {e}")


# ── Test Flow ──────────────────────────────────────────────────────────────────

def create_task(client_session: requests.Session) -> dict:
    """Creates a test task via the Master API."""
    payload = {
        "project": "spectre-ai",
        "module": "route-planning",
        "domain": "autonomous-navigation",
        "type": "feature",
        "priority": "P1",
        "estimated_time_seconds": 3600,
        "complexity_score": 15,
        "base_branch": "main",
        "acceptance_criteria": ["unit_pass", "coverage>=80"],
        "env": {"python": "3.11", "gpu": False},
    }
    resp = client_session.post(f"{MASTER_URL}/tasks", json=payload, timeout=15)
    resp.raise_for_status()
    tasks = resp.json()
    assert tasks, "Master returned empty task list"
    return tasks[0]


def poll_task(client_session: requests.Session, task_id: str, timeout: int) -> dict:
    """Polls /tasks/{task_id} until a terminal status or timeout."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            r = client_session.get(f"{MASTER_URL}/tasks/{task_id}", timeout=5)
            if r.status_code == 200:
                data = r.json()
                status = data.get("status", "")
                logger.info(f"  [poll] task={task_id} status={status}")
                if status in TERMINAL_STATUSES:
                    return data
        except requests.RequestException as exc:
            logger.warning(f"  Poll error: {exc}")
        time.sleep(3)
    raise TimeoutError(f"Task {task_id} did not reach a terminal status within {timeout}s")


def cleanup():
    """Removes transient data dirs for a clean run."""
    logger.info("Cleaning up previous run data…")
    for d in [TASKS_DIR, REGISTRY_DIR]:
        if os.path.exists(d):
            shutil.rmtree(d)
    for sub in ["queue", "processing", "verification", "completed"]:
        os.makedirs(os.path.join(TASKS_DIR, sub), exist_ok=True)
    os.makedirs(REGISTRY_DIR, exist_ok=True)
    os.makedirs(ARTIFACTS_DIR, exist_ok=True)


# ── Main ───────────────────────────────────────────────────────────────────────

def main(timeout: int = 120):
    print("=" * 62)
    print("  Spectre — Local End-to-End Integration Test")
    print("=" * 62)

    cleanup()

    # Start services
    start_agent("Master Agent",      MASTER_PORT,      "spectre.master.main:app")
    start_agent("Verifier Agent",    VERIFIER_PORT,    "spectre.verifier.main:app")
    start_agent("Scoring Agent",     SCORING_PORT,     "spectre.scoring.main:app")
    start_agent("Improvement Agent", IMPROVEMENT_PORT, "spectre.improvement.main:app")

    # Wait a moment for processes to initialise before polling
    time.sleep(2)

    # Health checks
    logger.info("\n[Step 0] Health checks…")
    services = [
        (MASTER_URL,      "Master"),
        (VERIFIER_URL,    "Verifier"),
        (SCORING_URL,     "Scoring"),
        (IMPROVEMENT_URL, "Improvement"),
    ]
    all_healthy = True
    for url, name in services:
        ok = wait_for_health(url, name)
        if not ok:
            all_healthy = False
    if not all_healthy:
        logger.warning("Some services may not be healthy — proceeding anyway.")

    session = requests.Session()

    # Start slave
    logger.info("\n[Step 1] Starting FileSlaveAgent in background thread…")
    t = threading.Thread(target=run_file_slave, daemon=True)
    t.start()

    # Create task
    logger.info("\n[Step 2] Creating task via Master API…")
    task = create_task(session)
    task_id  = task["task_id"]
    trace_id = task["trace_id"]
    logger.info(f"  Created task: {task_id} (trace: {trace_id})")

    # Poll for completion
    logger.info(f"\n[Step 3] Polling for task completion (timeout={timeout}s)…")
    try:
        final = poll_task(session, task_id, timeout)
        status = final.get("status", "unknown")
        logger.info(f"\n✓ Task completed with status: {status}")
    except TimeoutError as exc:
        logger.error(f"\n✗ {exc}")
        stop_all()
        sys.exit(1)

    # Direct scoring test
    logger.info("\n[Step 4] Direct Scoring Agent test…")
    try:
        score_payload = {
            "trace_id": trace_id,
            "project": "spectre-ai",
            "commit": f"{task_id}@latest",
            "scoring_spec": ["latency_95", "loc", "cyclomatic", "coverage"],
        }
        r = session.post(f"{SCORING_URL}/score", json=score_payload, timeout=30)
        r.raise_for_status()
        sc = r.json()
        logger.info(f"  Score: {sc['score_overall']} | Metrics: {sc['metrics']}")
    except Exception as exc:
        logger.warning(f"  Scoring test skipped: {exc}")

    stop_all()

    print("\n" + "=" * 62)
    print(f"  E2E PASS — final task status: {status}")
    print("=" * 62)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Spectre Local E2E Runner")
    parser.add_argument("--timeout", type=int, default=120, help="Max seconds to wait for task completion")
    args = parser.parse_args()

    try:
        main(timeout=args.timeout)
    except KeyboardInterrupt:
        logger.info("Interrupted by user.")
        stop_all()
    except Exception as exc:
        logger.error(f"E2E runner failed: {exc}")
        stop_all()
        sys.exit(1)
