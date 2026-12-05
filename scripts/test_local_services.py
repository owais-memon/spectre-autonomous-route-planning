import os
import sys
import time
import shutil
import logging
import subprocess
import threading
import signal
import requests
import json
from typing import List, Optional

# Configure Logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("local-e2e")

# Configuration
MASTER_PORT = 8000
VERIFIER_PORT = 8001
SCORING_PORT = 8002
IMPROVEMENT_PORT = 8003

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
TASKS_DIR = os.path.join(DATA_DIR, "tasks")
REGISTRY_DIR = os.path.join(DATA_DIR, "registry")

ENV_VARS = os.environ.copy()
ENV_VARS["QUEUE_MODE"] = "file"
ENV_VARS["FILE_QUEUE_DIR"] = os.path.join(TASKS_DIR, "queue")
ENV_VARS["MASTER_URL"] = f"http://localhost:{MASTER_PORT}"
ENV_VARS["VERIFIER_URL"] = f"http://localhost:{VERIFIER_PORT}"
ENV_VARS["SCORING_URL"] = f"http://localhost:{SCORING_PORT}"
ENV_VARS["IMPROVEMENT_URL"] = f"http://localhost:{IMPROVEMENT_PORT}"
# Add project root to PYTHONPATH
ENV_VARS["PYTHONPATH"] = BASE_DIR

processes: List[subprocess.Popen] = []

def cleanup_data():
    """Cleans up data directories to ensure a fresh state."""
    logger.info("Cleaning up data directories...")
    if os.path.exists(TASKS_DIR):
        shutil.rmtree(TASKS_DIR)
    if os.path.exists(REGISTRY_DIR):
        shutil.rmtree(REGISTRY_DIR)
    
    for d in ["queue", "processing", "verification", "completed"]:
        os.makedirs(os.path.join(TASKS_DIR, d), exist_ok=True)
    os.makedirs(REGISTRY_DIR, exist_ok=True)

def start_service(name: str, port: int, module: str) -> subprocess.Popen:
    """Starts a uvicorn service as a subprocess."""
    logger.info(f"Starting {name} on port {port}...")
    cmd = [
        sys.executable, "-m", "uvicorn", module,
        "--host", "127.0.0.1",
        "--port", str(port),
        "--log-level", "warning"
    ]
    proc = subprocess.Popen(
        cmd,
        cwd=BASE_DIR,
        env=ENV_VARS,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE
    )
    processes.append(proc)
    
    # Wait a bit for startup
    time.sleep(2)
    return proc

def run_file_slave():
    """Runs the FileSlaveAgent in a separate thread."""
    logger.info("Starting FileSlaveAgent...")
    # Import here to avoid issues if paths aren't set up yet
    sys.path.append(BASE_DIR)
    from spectre.slave.file_worker import FileSlaveAgent
    
    slave = FileSlaveAgent(worker_id="slave-1", data_dir=DATA_DIR)
    
    # We need a way to stop it, but for a test script, daemon thread is fine
    # It will die when main process dies
    try:
        slave.run()
    except Exception as e:
        logger.error(f"Slave agent failed: {e}")

def wait_for_services():
    """Checks if services are up."""
    endpoints = [
        (f"http://localhost:{MASTER_PORT}/health", "Master"),
        (f"http://localhost:{VERIFIER_PORT}/health", "Verifier"), # Assuming Verifier has health check
        (f"http://localhost:{SCORING_PORT}/health", "Scoring"),   # Assuming Scoring has health check
        (f"http://localhost:{IMPROVEMENT_PORT}/health", "Improvement") # Assuming Improvement has health check
    ]
    
    # We might need to implement health checks if they don't exist, 
    # but let's try connecting.
    
    for url, name in endpoints:
        retries = 10
        while retries > 0:
            try:
                requests.get(url, timeout=1)
                logger.info(f"{name} is up.")
                break
            except requests.RequestException:
                time.sleep(1)
                retries -= 1
        else:
            logger.warning(f"{name} might not be ready or doesn't have a /health endpoint.")

def terminat_processes():
    logger.info("Terminating processes...")
    for p in processes:
        p.terminate()
        try:
            p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            p.kill()

def main():
    try:
        cleanup_data()
        
        # Start Agents
        start_service("Master Agent", MASTER_PORT, "spectre.master.main:app")
        start_service("Verifier Agent", VERIFIER_PORT, "spectre.verifier.main:app")
        start_service("Scoring Agent", SCORING_PORT, "spectre.scoring.main:app")
        start_service("Improvement Agent", IMPROVEMENT_PORT, "spectre.improvement.main:app")
        
        wait_for_services()
        
        # Start Slave in a thread
        slave_thread = threading.Thread(target=run_file_slave, daemon=True)
        slave_thread.start()
        
        # Create Task
        logger.info("Creating task...")
        task_payload = {
            "project": "Spectre",
            "module": "TestModule",
            "domain": "TestDomain",
            "type": "feature",
            "priority": "medium",
            "estimated_time_seconds": 60,
            "complexity_score": 5,
            "base_branch": "main",
            "acceptance_criteria": ["Implement a function that returns True."],
            "env": {"python": "3.9"}
        }
        
        resp = requests.post(f"http://localhost:{MASTER_PORT}/tasks", json=task_payload)
        resp.raise_for_status()
        tasks = resp.json()
        if not tasks:
            logger.error("No tasks created.")
            return
        
        task_id = tasks[0]["task_id"]
        logger.info(f"Task created: {task_id}")
        
        # Poll for completion
        logger.info("Polling for task completion...")
        max_retries = 30 # 30 * 2s = 60s timeout
        while max_retries > 0:
            resp = requests.get(f"http://localhost:{MASTER_PORT}/tasks/{task_id}")
            if resp.status_code == 200:
                data = resp.json()
                status = data["status"]
                logger.info(f"Task Status: {status}")
                
                if status in ["ACCEPTED", "IMPROVEMENT_NEEDED"]:
                    logger.info(f"Task finished with status: {status}")
                    break
                if status == "verified_fail":
                    logger.error(f"Task failed verification! Details: {json.dumps(data, indent=2)}")
                    break
            
            time.sleep(2)
            max_retries -= 1
        else:
            logger.error("Timeout waiting for task completion.")
            
    except Exception as e:
        logger.error(f"Test failed: {e}")
    finally:
        terminat_processes()

if __name__ == "__main__":
    main()
