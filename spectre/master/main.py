import uuid
import logging
import os
from contextlib import asynccontextmanager
from typing import Dict, List, Optional, Any
from fastapi import FastAPI, HTTPException, BackgroundTasks
from pydantic import BaseModel
import httpx

from spectre.common.schemas import (
    TaskAssignment, TaskSubmission, VerifyRequest, VerifyResult, VerifyStatus,
    ScoringRequest, Scorecard, TaskStatus, TaskType, TaskPriority, Recommendation,
    TaskCreateRequest
)
from spectre.master.queue_manager import QueueManager
from spectre.master.database import Database
from spectre.master.task_splitter import TaskSplitter
from spectre.verifier.reviewer import MergeTokenSigner

# Logger setup
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("master-agent")

# Service URLs from environment
VERIFIER_URL = os.environ.get("VERIFIER_URL", "http://verifier-agent:8001")
SCORING_URL = os.environ.get("SCORING_URL", "http://scoring-agent:8002")
IMPROVEMENT_URL = os.environ.get("IMPROVEMENT_URL", "http://improvement-agent:8003")

# Initialize components
queue_manager = QueueManager()
db = Database()
task_splitter = TaskSplitter()
_token_signer = MergeTokenSigner()  # For validating merge tokens from Verifier


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting up Master Agent...")
    try:
        await queue_manager.connect()
        await db.init_db()
        logger.info("Master Agent ready.")
    except Exception as e:
        logger.error(f"Failed to connect dependencies on startup: {e}")
    yield
    await queue_manager.close()


from fastapi.staticfiles import StaticFiles

app = FastAPI(title="Spectre Master Agent", lifespan=lifespan)

# Mount dashboard
import os
dashboard_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "dashboard")
if os.path.exists(dashboard_path):
    app.mount("/dashboard", StaticFiles(directory=dashboard_path, html=True), name="dashboard")





@app.post("/tasks", response_model=List[TaskAssignment])
async def create_task(req: TaskCreateRequest):
    trace_id = f"trace-{uuid.uuid4()}"
    original_task_id = f"T-{uuid.uuid4().hex[:8]}"

    initial_task = TaskAssignment(
        trace_id=trace_id,
        task_id=original_task_id,
        project=req.project,
        module=req.module,
        domain=req.domain,
        type=req.type,
        priority=req.priority,
        estimated_time_seconds=req.estimated_time_seconds,
        complexity_score=req.complexity_score,
        base_branch=req.base_branch,
        acceptance_criteria=req.acceptance_criteria,
        env=req.env,
        assigned_to="pending"
    )

    tasks_to_process = task_splitter.split_task(initial_task)
    created_tasks = []

    for task in tasks_to_process:
        task_data = task.model_dump()
        await db.create_task(task_data)
        logger.info(f"Created task {task.task_id} (trace: {task.trace_id})")

        try:
            await queue_manager.publish_task(task)
            await db.update_task_status(task.task_id, TaskStatus.ASSIGNED.value)
            logger.info(f"Published task {task.task_id} to queue")
        except Exception as e:
            logger.error(f"Failed to publish task {task.task_id}: {e}")

        created_tasks.append(task)

    return created_tasks


@app.post("/tasks/{task_id}/submit")
async def submit_task(task_id: str, submission: TaskSubmission, background_tasks: BackgroundTasks):
    task = await db.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    logger.info(f"Task {task_id} submitted by slave. Artifact: {submission.artifact_ref}")
    await db.update_task_status(task_id, TaskStatus.SUBMITTED.value)

    # Prefer artifact_path (real filesystem path) for verifier; fall back to artifact_ref
    artifact_for_verify = submission.artifact_path or submission.artifact_ref

    # Trigger verification asynchronously
    background_tasks.add_task(trigger_verification, task_id, artifact_for_verify, task.trace_id)

    return {"status": "received", "task_id": task_id}


async def trigger_verification(task_id: str, artifact_ref: str, trace_id: str):
    """Posts a verify request to the Verifier Agent."""
    await db.update_task_status(task_id, TaskStatus.VERIFY_PENDING.value)
    logger.info(f"Triggering verification for task {task_id}")

    verify_req = VerifyRequest(
        task_id=task_id,
        trace_id=trace_id,
        artifact_ref=artifact_ref,
        artifact_path=artifact_ref,  # For file-based artifacts
        tests=["lint", "unit"],
        budget={"cpu_hours": 1, "memory_gb": 4}
    )

    async with httpx.AsyncClient(timeout=30.0) as client:
        try:
            resp = await client.post(f"{VERIFIER_URL}/verify", json=verify_req.model_dump())
            resp.raise_for_status()
            logger.info(f"Verification triggered for {task_id}")
        except Exception as e:
            logger.error(f"Failed to trigger verification for {task_id}: {e}")


@app.post("/tasks/{task_id}/verify-result")
async def receive_verify_result(task_id: str, result: VerifyResult, background_tasks: BackgroundTasks):
    task = await db.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    logger.info(f"Received verification result for {task_id}: {result.verify_status}")

    if result.verify_status == VerifyStatus.PASSED:
        # Validate merge token — Master will not merge without a valid signed token
        if not result.merge_token:
            logger.error(f"Task {task_id}: PASSED result missing merge token. Rejecting.")
            raise HTTPException(status_code=403, detail="Merge token required for PASSED verification")

        token_valid, token_task_id = _token_signer.verify(result.merge_token)
        if not token_valid or token_task_id != task_id:
            logger.error(f"Task {task_id}: Invalid or mismatched merge token. Rejecting merge.")
            raise HTTPException(status_code=403, detail="Invalid or mismatched merge token")

        logger.info(f"Task {task_id}: Merge token validated. Accepting merge.")
        await db.update_task_status(task_id, TaskStatus.VERIFIED_MERGED.value, result.model_dump())
        # Trigger scoring asynchronously
        background_tasks.add_task(trigger_scoring, task_id, result.trace_id, task.project)
    else:
        await db.update_task_status(task_id, TaskStatus.VERIFIED_FAIL.value, result.model_dump())
        logger.warning(f"Task {task_id} failed verification. Failed tests: {result.failed_tests}")

    return {"status": "processed", "task_id": task_id}


async def trigger_scoring(task_id: str, trace_id: str, project: str):
    """Posts a scoring request to the Scoring Agent."""
    logger.info(f"Triggering scoring for task {task_id}")

    scoring_req = ScoringRequest(
        trace_id=trace_id,
        project=project,
        commit=f"{task_id}@latest",
        scoring_spec=["latency_95", "cpu_efficiency", "loc", "cyclomatic", "coverage", "readability"]
    )

    async with httpx.AsyncClient(timeout=60.0) as client:
        try:
            resp = await client.post(f"{SCORING_URL}/score", json=scoring_req.model_dump())
            resp.raise_for_status()
            scorecard = Scorecard(**resp.json())
            logger.info(f"Received scorecard for {task_id}: score={scorecard.score_overall}")

            # Process scorecard
            await process_scorecard(task_id, scorecard)
        except Exception as e:
            logger.error(f"Failed to trigger scoring for {task_id}: {e}")


async def process_scorecard(task_id: str, scorecard: Scorecard):
    """Processes a scorecard: marks task accepted or triggers improvement."""
    await db.update_task_status(task_id, TaskStatus.SCORED.value)

    if scorecard.score_overall >= 70:
        await db.update_task_status(task_id, TaskStatus.ACCEPTED.value)
        logger.info(f"Task {task_id} ACCEPTED with score {scorecard.score_overall}")
    else:
        await db.update_task_status(task_id, TaskStatus.IMPROVEMENT_NEEDED.value)
        logger.warning(f"Task {task_id} needs improvement. Score: {scorecard.score_overall}")
        # Trigger improvement agent
        await trigger_improvement(task_id, scorecard)


async def trigger_improvement(task_id: str, scorecard: Scorecard):
    """Posts scorecard to Improvement Agent to generate remediation tasks."""
    logger.info(f"Triggering improvement agent for task {task_id}")

    async with httpx.AsyncClient(timeout=30.0) as client:
        try:
            resp = await client.post(
                f"{IMPROVEMENT_URL}/generate-improvements",
                json=scorecard.model_dump()
            )
            resp.raise_for_status()
            result = resp.json()
            logger.info(f"Improvement agent response for {task_id}: {result}")
        except Exception as e:
            logger.error(f"Failed to trigger improvement for {task_id}: {e}")


@app.post("/tasks/{task_id}/scorecard")
async def receive_scorecard(task_id: str, scorecard: Scorecard, background_tasks: BackgroundTasks):
    """Alternative endpoint: Scoring Agent can push scorecard directly."""
    task = await db.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    logger.info(f"Received scorecard for {task_id}: score={scorecard.score_overall}")
    background_tasks.add_task(process_scorecard, task_id, scorecard)
    return {"status": "scorecard_received", "score": scorecard.score_overall}


@app.get("/tasks/{task_id}")
async def get_task_status(task_id: str):
    task = await db.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return {"task_id": task.task_id, "status": task.status, "module": task.module}


@app.get("/tasks")
async def list_tasks(status: Optional[str] = None):
    tasks = await db.list_tasks(status)
    return [{"task_id": t.task_id, "status": t.status, "module": t.module} for t in tasks]


@app.get("/health")
async def health():
    return {"status": "ok", "service": "master-agent"}
