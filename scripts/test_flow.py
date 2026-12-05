import os
import sys
import time
import shutil
import glob
from concurrent.futures import ThreadPoolExecutor

# Ensure src is in path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from spectre.master.orchestrator import MasterAgent
from spectre.slave.worker import SlaveAgent
from spectre.verifier.reviewer import VerifierAgent

def clear_data():
    if os.path.exists("data/tasks"):
        shutil.rmtree("data/tasks")
    os.makedirs("data/tasks/queue")
    os.makedirs("data/tasks/processing")
    os.makedirs("data/tasks/verification")
    os.makedirs("data/tasks/completed")
    
    if os.path.exists("data/artifacts"):
        shutil.rmtree("data/artifacts")

def run_test():
    print("=== Starting Integration Test ===")
    clear_data()
    
    master = MasterAgent()
    slave = SlaveAgent("worker-test-01")
    verifier = VerifierAgent()
    
    # 1. Master creates task
    print("\n[Step 1] Master creating task...")
    task = master.create_task("planning", "core", "Implement Dijkstra")
    time.sleep(1)
    
    assert len(glob.glob("data/tasks/queue/*.json")) == 1, "Task not in queue"
    
    # 2. Slave picks up task
    print("\n[Step 2] Slave processing task...")
    fetched = slave.fetch_task()
    assert fetched is not None, "Slave failed to fetch task"
    t, path = fetched
    slave.execute_task(t, path)
    
    assert len(glob.glob("data/tasks/verification/*.json")) == 1, "Task not in verification"
    
    # 3. Verifier checks task
    print("\n[Step 3] Verifier verifying task...")
    verifier_path = verifier.fetch_submission()
    assert verifier_path is not None, "Verifier failed to fetch submission"
    verifier.verify_task(verifier_path)
    
    assert len(glob.glob("data/tasks/completed/*.json")) == 1, "Task not in completed"
    
    print("\n=== Integration Test PASSED ===")

if __name__ == "__main__":
    run_test()
