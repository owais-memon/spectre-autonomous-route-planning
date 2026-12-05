import logging
import os
import uuid
from typing import List, Dict, Any
from fastapi import FastAPI
from pydantic import BaseModel
import httpx

from spectre.common.schemas import Scorecard, Recommendation, TaskType, TaskPriority

# Logger setup
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("improvement-agent")

MASTER_URL = os.environ.get("MASTER_URL", "http://master-agent:8000")

app = FastAPI(title="Spectre Improvement Agent")


def build_remediation_task(rec: Recommendation, scorecard: Scorecard) -> Dict[str, Any]:
    """Builds a task creation payload from a recommendation."""
    return {
        "project": scorecard.trace_id.split("-")[0] if "-" in scorecard.trace_id else "spectre-ai",
        "module": rec.module,
        "domain": "improvement",
        "type": TaskType.REFACTOR.value,
        "priority": TaskPriority.P1.value if rec.priority == "high" else TaskPriority.P2.value,
        "estimated_time_seconds": 7200,
        "complexity_score": 15,
        "base_branch": "main",
        "acceptance_criteria": [
            "unit_pass",
            "coverage>=80",
            f"improvement: {rec.desc[:80]}"
        ],
        "env": {"python": "3.11"}
    }


@app.post("/generate-improvements")
async def generate_improvements(scorecard: Scorecard):
    logger.info(
        f"Received scorecard for improvement generation: "
        f"trace={scorecard.trace_id}, score={scorecard.score_overall}"
    )

    if scorecard.score_overall >= 70:
        logger.info("Score is acceptable (>=70). No improvements needed.")
        return {"status": "no_action", "score": scorecard.score_overall}

    if not scorecard.recommendations:
        logger.info("Score < 70 but no recommendations provided.")
        return {"status": "no_recommendations", "score": scorecard.score_overall}

    created_tasks = []
    errors = []

    async with httpx.AsyncClient(timeout=15.0) as client:
        for rec in scorecard.recommendations:
            task_payload = build_remediation_task(rec, scorecard)
            logger.info(
                f"Creating remediation task for module={rec.module}, "
                f"priority={rec.priority}: {rec.desc}"
            )
            try:
                resp = await client.post(f"{MASTER_URL}/tasks", json=task_payload)
                resp.raise_for_status()
                tasks = resp.json()
                created_tasks.extend(tasks if isinstance(tasks, list) else [tasks])
                logger.info(f"Created {len(tasks)} remediation task(s) for: {rec.desc}")
            except Exception as e:
                logger.error(f"Failed to create remediation task for {rec.module}: {e}")
                errors.append({"module": rec.module, "error": str(e)})

    return {
        "status": "tasks_generated",
        "score": scorecard.score_overall,
        "tasks_created": len(created_tasks),
        "errors": errors,
        "task_ids": [t.get("task_id") for t in created_tasks if isinstance(t, dict)]
    }


@app.get("/health")
async def health():
    return {"status": "ok", "service": "improvement-agent"}
