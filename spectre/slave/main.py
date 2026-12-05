import asyncio
import logging
import uuid
import json
import os
import httpx
import aio_pika
from fastapi import FastAPI
from spectre.common.schemas import (
    TaskAssignment, TaskSubmission, TaskStatus, UnitTestResult, StaticAnalysisResult
)
from spectre.slave.worker import FeatureBranchManager, TestHarness, ArtifactPublisher, generate_artifact

# Logger setup
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("slave-agent")

MASTER_URL = os.environ.get("MASTER_URL", "http://master-agent:8000")
AMQP_URL   = os.environ.get("AMQP_URL", "amqp://guest:guest@rabbitmq:5672/")
ARTIFACTS_DIR = os.environ.get("ARTIFACTS_DIR", "data/artifacts")
REGISTRY_DIR  = os.environ.get("ARTIFACT_REGISTRY_DIR", "data/registry")

# Initialize worker components
branch_mgr = FeatureBranchManager(branches_dir=os.path.join("data", "branches"))
harness    = TestHarness()
publisher  = ArtifactPublisher(registry_dir=REGISTRY_DIR)


# FastAPI app (for health checks / benchmarker)
app = FastAPI(title="Spectre Slave Agent")


@app.get("/health")
async def health():
    return {"status": "ok", "agent": "slave"}


# ─── Task Execution ────────────────────────────────────────────────────────────

async def process_task(message: aio_pika.IncomingMessage):
    async with message.process():
        try:
            body = message.body.decode()
            logger.info("Received task message")
            task_data = json.loads(body)
            # Ensure we handle TaskAssignment schema
            # If message is raw dict, validate it
            task = TaskAssignment(**task_data)
            await execute_task(task)
        except Exception as e:
            logger.error(f"Failed to process task: {e}", exc_info=True)


async def execute_task(task: TaskAssignment):
    logger.info(f"Executing task {task.task_id} [{task.module}]...")

    # 1. Create Feature Branch
    # (In a real container, we might skip this or clone a fresh repo,
    # but we follow the logic for a stateful workspace-based agent)
    # BranchManager.create_branch returns just the branch name string (or tuple in some versions, checking Step 343: returns str)
    # Wait, Step 343 code: returns str. 
    # file_worker.py Step 348 code: returns str.
    
    branch_name = await asyncio.to_thread(
        branch_mgr.create_branch,
        task.task_id, task.module, task.base_branch
    )

    # 2. Generate Artifact (Write code)
    artifact_rel = f"{task.task_id}.py"
    artifact_path = os.path.join(ARTIFACTS_DIR, artifact_rel)
    
    # Simulate work time
    await asyncio.sleep(1)
    
    # Write file
    await asyncio.to_thread(generate_artifact, task, artifact_path)

    # 3. Run Test Harness (Syntax check + Linter)
    # We run this in a thread to verify the code *before* submission
    test_result = await asyncio.to_thread(harness.run, artifact_path)
    test_passed = test_result.passed
    metrics = {
        "passed": 0, # harness result structure might vary, relying on result attributes
        "failed": 0,
        "coverage": test_result.coverage_pct if hasattr(test_result, 'coverage_pct') else 0.0,
        "issues": len([s for s in test_result.stages if not s.passed])
    }
    
    logger.info(f"Pre-submission test harness: {'PASS' if test_passed else 'FAIL'}")

    # 4. Commit to Git (Best effort)
    await asyncio.to_thread(branch_mgr.commit_artifact, artifact_path, task.task_id, branch_name)

    # 5. Publish to Registry
    # This gives us a permanent, immutable reference (URI)
    # Signature: publish(task_id, project, module, domain, branch, acceptance_criteria, artifact_content=None)
    with open(artifact_path, "r") as f:
        content = f.read()

    pub_result = await asyncio.to_thread(
        publisher.publish,
        task.task_id,
        task.project,
        task.module,
        task.domain,
        branch_name,
        task.acceptance_criteria,
        content
    )
    # Returns dict with artifact_ref
    artifact_ref = pub_result["artifact_ref"]
    registry_path = pub_result["artifact_path"]

    # 6. Build Submission
    submission = TaskSubmission(
        trace_id=task.trace_id,
        task_id=task.task_id,
        status=TaskStatus.SUBMITTED,
        artifact_ref=artifact_ref,       # URI for Master/Verifier
        artifact_path=artifact_path,     # Local path for easy debugging/access
        branch=branch_name,
        unit_test=UnitTestResult(
            passed=metrics.get("passed", 0),
            failed=metrics.get("failed", 0),
            coverage=metrics.get("coverage", 0.0)
        ),
        static_analysis=StaticAnalysisResult(
            issues=metrics.get("issues", 0),
            max_severity=metrics.get("max_severity", "none")
        ),
        notes=f"Implemented {task.module}. Tests passed: {test_passed}."
    )

    # 7. Submit to Master with retry
    for attempt in range(3):
        async with httpx.AsyncClient(timeout=30.0) as client:
            try:
                resp = await client.post(
                    f"{MASTER_URL}/tasks/{task.task_id}/submit",
                    json=submission.model_dump()
                )
                resp.raise_for_status()
                logger.info(f"Submitted task {task.task_id} successfully")
                return
            except Exception as e:
                logger.warning(f"Submit attempt {attempt+1} failed: {e}")
                await asyncio.sleep(2 ** attempt)

    logger.error(f"All submit attempts failed for task {task.task_id}")


# ─── Queue Consumer ────────────────────────────────────────────────────────────

async def run_consumer():
    logger.info("Slave Agent consumer starting. Connecting to RabbitMQ...")
    while True:
        try:
            connection = await aio_pika.connect_robust(AMQP_URL)
            break
        except Exception as e:
            logger.warning(f"RabbitMQ connection failed, retrying in 5s: {e}")
            await asyncio.sleep(5)

    channel = await connection.channel()
    queue   = await channel.declare_queue("task_queue", durable=True)
    logger.info("Waiting for tasks...")
    await queue.consume(process_task)

    try:
        await asyncio.Future()
    finally:
        await connection.close()


# ─── Entrypoint ────────────────────────────────────────────────────────────────

async def main():
    """Run both the FastAPI server and the queue consumer concurrently."""
    import uvicorn
    config = uvicorn.Config(app, host="0.0.0.0", port=8000, log_level="info")
    server = uvicorn.Server(config)
    await asyncio.gather(
        server.serve(),
        run_consumer(),
    )


if __name__ == "__main__":
    asyncio.run(main())
