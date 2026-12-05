"""
test_master_persistence.py — Unit tests for Master Agent task creation & persistence.

Uses httpx.AsyncClient with ASGITransport so the async lifespan runs correctly,
and overrides QUEUE_MODE=file+DATABASE_URL=memory to isolate from other test modules.

Key design: ALL fixtures are function-scoped so env overrides are applied BEFORE
the app module's module-level db singleton is used.
"""
import os
import importlib
import sys
import pytest
import pytest_asyncio
import httpx

# ── Set env vars BEFORE any app module is imported ───────────────────────────
os.environ["QUEUE_MODE"]    = "file"
os.environ["FILE_QUEUE_DIR"] = "data/tasks/queue"
os.environ["DATABASE_URL"]  = "sqlite+aiosqlite:///:memory:"


def _fresh_app():
    """
    Reload spectre.master.database and spectre.master.main so the module-level
    `db = Database()` picks up our DATABASE_URL env override fresh.
    Returns the new FastAPI app and the new Database instance.
    """
    import spectre.master.database as db_mod
    importlib.reload(db_mod)

    import spectre.master.main as main_mod
    importlib.reload(main_mod)
    return main_mod.app, main_mod.db


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture()
def anyio_backend():
    return "asyncio"


@pytest_asyncio.fixture()
async def async_client():
    """Returns an async test client backed by a freshly-reloaded app with in-memory DB."""
    fresh_app, fresh_db = _fresh_app()
    # Manually initialise the in-memory DB schema (lifespan not triggered by ASGITransport)
    await fresh_db.init_db()
    transport = httpx.ASGITransport(app=fresh_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


# ── Tests ─────────────────────────────────────────────────────────────────────

_SIMPLE_TASK = {
    "project": "spectre",
    "module": "test-module",
    "domain": "test-domain",
    "type": "feature",
    "priority": "medium",
    "estimated_time_seconds": 100,
    "complexity_score": 10,   # Below threshold of 20 → no split
    "base_branch": "main",
    "acceptance_criteria": ["pass"],
    "env": {"python": "3.10"}
}

_COMPLEX_TASK = {
    "project": "spectre",
    "module": "complex-module",
    "domain": "test-domain",
    "type": "feature",
    "priority": "high",
    "estimated_time_seconds": 4000,
    "complexity_score": 25,   # Above threshold of 20 → splits into 2
    "base_branch": "main",
    "acceptance_criteria": ["pass"],
    "env": {"python": "3.10"}
}


@pytest.mark.anyio
async def test_create_simple_task(async_client):
    """A low-complexity task should NOT be split — returns exactly 1 task."""
    response = await async_client.post("/tasks", json=_SIMPLE_TASK)
    assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"
    data = response.json()
    assert isinstance(data, list)
    assert len(data) == 1, f"Expected 1 task, got {len(data)}"
    assert data[0]["complexity_score"] == 10


@pytest.mark.anyio
async def test_create_complex_task_splits(async_client):
    """A high-complexity task (above threshold=20) should be split into 2 subtasks."""
    response = await async_client.post("/tasks", json=_COMPLEX_TASK)
    assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"
    data = response.json()
    assert isinstance(data, list)
    assert len(data) == 2, f"Expected 2 tasks after split, got {len(data)}"
    # Each sub-task gets complexity_score // 2 = 12
    assert data[0]["complexity_score"] == 12
    assert "part1" in data[0]["task_id"]
    assert "part2" in data[1]["task_id"]


@pytest.mark.anyio
async def test_get_task_by_id(async_client):
    """Created task should be retrievable by task_id."""
    create_resp = await async_client.post("/tasks", json={
        **_SIMPLE_TASK,
        "module": "persistence-check",
    })
    assert create_resp.status_code == 200
    task_id = create_resp.json()[0]["task_id"]

    get_resp = await async_client.get(f"/tasks/{task_id}")
    assert get_resp.status_code == 200
    assert get_resp.json()["task_id"] == task_id


@pytest.mark.anyio
async def test_task_not_found(async_client):
    """Non-existent task should return 404."""
    resp = await async_client.get("/tasks/nonexistent-task-id-xyz-abc")
    assert resp.status_code == 404


@pytest.mark.anyio
async def test_list_tasks_endpoint(async_client):
    """List tasks endpoint should return a list."""
    resp = await async_client.get("/tasks")
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


@pytest.mark.anyio
async def test_health_endpoint(async_client):
    """Health endpoint should return ok."""
    resp = await async_client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"
