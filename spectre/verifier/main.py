import logging
import asyncio
import os
from fastapi import FastAPI, BackgroundTasks

from spectre.common.schemas import VerifyRequest, VerifyResult, VerifyStatus
from spectre.verifier.reviewer import VerifierAgent

# Logger setup
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("verifier-agent")

MASTER_URL = os.environ.get("MASTER_URL", "http://master-agent:8000")

app = FastAPI(title="Spectre Verifier Agent")
agent = VerifierAgent()


@app.post("/verify")
async def verify_artifact(req: VerifyRequest, background_tasks: BackgroundTasks):
    """
    Receives a verification request from Master, runs verification in background,
    and posts the result (with signed merge token) back to Master.
    """
    logger.info(f"Received verification request for task {req.task_id}")
    background_tasks.add_task(run_verification, req)
    return {"status": "verification_started", "task_id": req.task_id}


async def run_verification(req: VerifyRequest):
    artifact_path = req.artifact_path or req.artifact_ref or "."
    logger.info(f"Running verification for {req.task_id} on {artifact_path}...")

    # Run blocking subprocess calls in a thread pool executor
    report = await asyncio.to_thread(
        agent.verify_artifact,
        artifact_path,
        req.task_id,
        req.trace_id,
        req.test_path
    )

    logger.info(f"Verification finished for {req.task_id}. Status: {report.status}")

    # Post result back to Master (uses HMAC-signed merge token from reviewer)
    await asyncio.to_thread(
        agent.report_to_master,
        req.task_id,
        req.trace_id,
        report
    )


@app.get("/health")
async def health():
    return {"status": "ok", "service": "verifier-agent"}
