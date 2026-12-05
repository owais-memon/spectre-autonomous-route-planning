import asyncio
import httpx
import time
import logging
import sys
import uuid
import os
from typing import Optional, Dict, Any

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)]
)
logger = logging.getLogger("integration-test")

# Service URLs (assuming docker-compose up is running)
MASTER_URL = "http://localhost:8000"
VERIFIER_URL = "http://localhost:8001"
SCORING_URL = "http://localhost:8002"
IMPROVEMENT_URL = "http://localhost:8003"
# Slave doesn't have a public API we interact with directly in this test, 
# but we verify its effects via Master.

async def waiting_for_services(timeout: int = 60):
    """Wait for all agent APIs to be responsive."""
    logger.info("Waiting for services to be ready...")
    start_time = time.time()
    services = {
        "Master": f"{MASTER_URL}/health",
        "Verifier": f"{VERIFIER_URL}/health",
        "Scoring": f"{SCORING_URL}/health",
        "Improvement": f"{IMPROVEMENT_URL}/health",
    }
    
    async with httpx.AsyncClient(timeout=5.0) as client:
        while time.time() - start_time < timeout:
            results = {}
            for name, url in services.items():
                try:
                    resp = await client.get(url)
                    results[name] = resp.status_code == 200
                except Exception:
                    results[name] = False
            
            if all(results.values()):
                logger.info("All services are HEALTHY.")
                return True
            
            # Print specific missing services
            missing = [k for k,v in results.items() if not v]
            logger.info(f"Waiting for services: {missing}")
            await asyncio.sleep(2)
            
    logger.error("Timed out waiting for services.")
    return False

async def run_e2e_test():
    """
    Executes the End-to-End integration test for Spectre.
    Flow:
      1. Create Task (Master)
      2. Poll Task (Master) -> Wait for SLAVE to pick up -> SUBMITTED
      3. Wait for VERIFIER to pass -> VERIFIED_MERGED
      4. Wait for SCORING -> SCORED -> ACCEPTED (or IMPROVEMENT_NEEDED)
    """
    logger.info(f"Connecting to Master at {MASTER_URL}")
    if not await waiting_for_services():
        logger.error("Services not ready. Ensure 'docker-compose up' is running.")
        sys.exit(1)

    # 1. Create a Task
    task_payload = {
        "project": "spectre",
        "module": "pathfinding",
        "domain": "navigation",
        "type": "feature",
        "priority": "high",
        "estimated_time_seconds": 60,
        "complexity_score": 10, # Low complexity to avoid splitting (threshold=20)
        "base_branch": "main",
        "acceptance_criteria": ["Calculate Euclidean distance", "Handle API errors"],
        "env": {"python": "3.10"}
    }

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            logger.info(f"Creating task via {MASTER_URL}/tasks...")
            resp = await client.post(f"{MASTER_URL}/tasks", json=task_payload)
            if resp.status_code != 200:
                logger.error(f"Failed to create task: {resp.text}")
                sys.exit(1)
            
            created_tasks = resp.json()
            if not created_tasks:
                logger.error("No tasks returned from creation.")
                sys.exit(1)
                
            task_id = created_tasks[0]["task_id"]
            logger.info(f"Task Created: {task_id}. Monitoring state transitions...")

            # 2. Poll for Status Changes
            # Expected sequence: CREATED -> ASSIGNED -> SUBMITTED -> VERIFIED_MERGED -> SCORED -> ACCEPTED
            
            start_time = time.time()
            max_duration = 300 # 5 minutes max for full flow
            
            last_status = None
            while time.time() - start_time < max_duration:
                try:
                    resp = await client.get(f"{MASTER_URL}/tasks/{task_id}")
                    if resp.status_code != 200:
                        logger.warning(f"Could not fetch task {task_id}: {resp.status_code}")
                        await asyncio.sleep(2)
                        continue
                        
                    task_data = resp.json()
                    status = task_data["status"]
                    
                    if status != last_status:
                        logger.info(f"Task {task_id} transitioned to: {status}")
                        last_status = status

                    # Check for terminal states or specific progress
                    if status == "accepted":
                        logger.info("✅ SUCCESS: Task reached ACCEPTED state.")
                        validate_outcome(task_data)
                        return

                    if status == "improvement_needed":
                        logger.info("✅ SUCCESS: Task reached IMPROVEMENT_NEEDED state (Scoring logic triggered).")
                        validate_outcome(task_data)
                        return

                    if status == "verified_fail":
                        logger.error("❌ FAILURE: Task failed verification.")
                        if 'verification_result' in task_data:
                             logger.error(f"Verification Result: {task_data['verification_result']}")
                        sys.exit(1)

                except Exception as e:
                     logger.warning(f"Polling error: {e}")

                await asyncio.sleep(2)

            logger.error(f"❌ TIMEOUT: Task {task_id} did not reach terminal state. Last status: {last_status}")
            sys.exit(1)
            
    except Exception as e:
        logger.error(f"Test Execution Failed: {e}")
        sys.exit(1)

def validate_outcome(task_data: Dict[str, Any]):
    """Verify outcome details (merge token presence, artifacts, etc)."""
    verify_res = task_data.get("verification_result", {})
    if not verify_res:
        logger.warning("Warning: No verification result found in task data.")
    else:
        token = verify_res.get("merge_token")
        if token:
            logger.info(f"Outcome: Merge Token found: {token[:20]}...")
        else:
            logger.error("Outcome Error: PASSED/ACCEPTED task missing merge token!")
    
    logger.info("E2E Test completed successfully.")

if __name__ == "__main__":
    try:
        asyncio.run(run_e2e_test())
    except KeyboardInterrupt:
        logger.info("Test interrupted.")
