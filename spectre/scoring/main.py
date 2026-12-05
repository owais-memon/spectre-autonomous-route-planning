import logging
import os
import random
from typing import Dict, List
from fastapi import FastAPI, HTTPException, BackgroundTasks
import httpx
import asyncio

from spectre.common.schemas import ScoringRequest, Scorecard, Recommendation
from spectre.scoring.static_analyzer import StaticAnalyzer
from spectre.scoring.benchmarker import Benchmarker

# Logger setup
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("scoring-agent")

MASTER_URL = os.environ.get("MASTER_URL", "http://master-agent:8000")
ARTIFACTS_DIR = os.environ.get("ARTIFACTS_DIR", "data/artifacts")

app = FastAPI(title="Spectre Scoring Agent")
static_analyzer = StaticAnalyzer()
benchmarker = Benchmarker()


@app.post("/score", response_model=Scorecard)
async def score_artifact(req: ScoringRequest, background_tasks: BackgroundTasks):
    logger.info(f"Received scoring request for trace={req.trace_id}, commit={req.commit}")

    # Determine artifact path from commit (task_id@latest → task_id.py)
    task_id = req.commit.split("@")[0] if "@" in req.commit else req.commit
    artifact_path = os.path.join(ARTIFACTS_DIR, f"{task_id}.py")

    # Fall back to analyzing the whole spectre module if artifact not found
    if not os.path.exists(artifact_path):
        logger.warning(f"Artifact not found at {artifact_path}, analyzing spectre module instead.")
        artifact_path = "spectre"

    # 1. Static Analysis (run in thread to avoid blocking)
    static_metrics = await asyncio.to_thread(static_analyzer.analyze, artifact_path)
    logger.info(f"Static metrics: {static_metrics}")

    # 2. Benchmarking (mock — no real service to hit in dev)
    bench_metrics = {"latency_p95": random.uniform(20, 150), "throughput_rps": random.uniform(50, 500)}
    logger.info(f"Benchmark metrics: {bench_metrics}")

    # 3. Calculate Score
    scorecard = calculate_score(req, static_metrics, bench_metrics)
    logger.info(f"Score for {req.trace_id}: {scorecard.score_overall}")

    # 4. Post scorecard back to Master (fire-and-forget)
    background_tasks.add_task(post_scorecard_to_master, task_id, scorecard)

    return scorecard


def calculate_score(req: ScoringRequest, static: Dict, bench: Dict) -> Scorecard:
    """Calculates a weighted score from static analysis and benchmark metrics."""
    # Normalize metrics to 0-100 scale
    loc = static.get("loc", 0)
    loc_score = max(0.0, 100.0 - (loc / 50.0))  # <5000 LOC is good

    avg_complexity = static.get("cyclomatic_complexity_avg", 0)
    comp_score = max(0.0, 100.0 - (avg_complexity * 5.0))  # avg < 10 is good

    avg_mi = static.get("maintainability_index_avg", 0)
    mi_score = min(100.0, float(avg_mi))  # MI > 65 is good

    latency = bench.get("latency_p95", 200)
    lat_score = max(0.0, 100.0 - (latency / 2.0))  # <100ms is good

    metrics = {
        "loc_score": round(loc_score, 2),
        "complexity_score": round(comp_score, 2),
        "mi_score": round(mi_score, 2),
        "latency_score": round(lat_score, 2),
    }

    # Weighted average (from workflow spec)
    weights = {
        "loc_score": 0.10,
        "complexity_score": 0.25,
        "mi_score": 0.15,
        "latency_score": 0.50,
    }
    score_overall = int(sum(metrics[k] * weights[k] for k in metrics))

    recommendations = []
    if score_overall < 70:
        if comp_score < 50:
            recommendations.append(Recommendation(
                module=req.project,
                priority="high",
                desc="High cyclomatic complexity detected. Refactor complex functions."
            ))
        if lat_score < 50:
            recommendations.append(Recommendation(
                module=req.project,
                priority="high",
                desc="High latency detected (p95 > 100ms). Optimize hot paths."
            ))
        if mi_score < 50:
            recommendations.append(Recommendation(
                module=req.project,
                priority="medium",
                desc="Low maintainability index. Add docstrings and simplify logic."
            ))

    return Scorecard(
        trace_id=req.trace_id,
        score_overall=score_overall,
        metrics=metrics,
        recommendations=recommendations
    )


async def post_scorecard_to_master(task_id: str, scorecard: Scorecard):
    """Posts the scorecard to Master Agent's /tasks/{id}/scorecard endpoint."""
    async with httpx.AsyncClient(timeout=15.0) as client:
        try:
            resp = await client.post(
                f"{MASTER_URL}/tasks/{task_id}/scorecard",
                json=scorecard.model_dump()
            )
            resp.raise_for_status()
            logger.info(f"Posted scorecard for {task_id} to Master: score={scorecard.score_overall}")
        except Exception as e:
            logger.error(f"Failed to post scorecard to Master for {task_id}: {e}")


@app.get("/health")
async def health():
    return {"status": "ok", "service": "scoring-agent"}
