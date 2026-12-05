from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker, declarative_base
from sqlalchemy import Column, String, Integer, JSON, DateTime, select
from datetime import datetime
import os

Base = declarative_base()


class TaskModel(Base):
    __tablename__ = "tasks"

    task_id = Column(String, primary_key=True, index=True)
    trace_id = Column(String, index=True)
    project = Column(String)
    module = Column(String)
    domain = Column(String)
    type = Column(String)
    priority = Column(String)
    description = Column(String, nullable=True)
    estimated_time_seconds = Column(Integer)
    complexity_score = Column(Integer)
    base_branch = Column(String)
    acceptance_criteria = Column(JSON)
    env = Column(JSON, nullable=True)
    status = Column(String)
    assigned_to = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    artifact_path = Column(String, nullable=True)
    artifact_ref = Column(String, nullable=True)
    verification_result = Column(JSON, nullable=True)


class Database:
    def __init__(self, db_url: str | None = None):
        if db_url is None:
            db_url = os.environ.get(
                "DATABASE_URL",
                "sqlite+aiosqlite:///./spectre_master.db"
            )
        self.engine = create_async_engine(db_url, echo=False)
        self.SessionLocal = sessionmaker(
            bind=self.engine,
            class_=AsyncSession,
            expire_on_commit=False
        )

    async def init_db(self):
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    def task_to_dict(self, task: TaskModel) -> dict:
        """Convert SQLAlchemy TaskModel to a JSON-serializable dict."""
        return {
            "task_id": task.task_id,
            "trace_id": task.trace_id,
            "project": task.project,
            "module": task.module,
            "domain": task.domain,
            "type": task.type,
            "priority": task.priority,
            "description": task.description,
            "estimated_time_seconds": task.estimated_time_seconds,
            "complexity_score": task.complexity_score,
            "base_branch": task.base_branch,
            "acceptance_criteria": task.acceptance_criteria,
            "env": task.env,
            "status": task.status,
            "assigned_to": task.assigned_to,
            "created_at": task.created_at.isoformat() if task.created_at else None,
            "updated_at": task.updated_at.isoformat() if task.updated_at else None,
            "artifact_path": task.artifact_path,
            "artifact_ref": task.artifact_ref,
            "verification_result": task.verification_result,
        }

    async def create_task(self, task_data: dict):
        # Only keep fields that exist on the model
        allowed = {c.name for c in TaskModel.__table__.columns}
        filtered = {k: v for k, v in task_data.items() if k in allowed}
        async with self.SessionLocal() as session:
            db_task = TaskModel(**filtered)
            session.add(db_task)
            await session.commit()
            await session.refresh(db_task)
            return db_task

    async def get_task(self, task_id: str):
        async with self.SessionLocal() as session:
            result = await session.execute(
                select(TaskModel).filter(TaskModel.task_id == task_id)
            )
            return result.scalars().first()

    async def update_task_status(self, task_id: str, status: str, verification_result: dict = None):
        async with self.SessionLocal() as session:
            result = await session.execute(
                select(TaskModel).filter(TaskModel.task_id == task_id)
            )
            task = result.scalars().first()
            if task:
                task.status = status
                task.updated_at = datetime.utcnow()
                if verification_result:
                    task.verification_result = verification_result
                await session.commit()
                await session.refresh(task)
            return task

    async def list_tasks(self, status: str = None):
        async with self.SessionLocal() as session:
            query = select(TaskModel)
            if status:
                query = query.filter(TaskModel.status == status)
            result = await session.execute(query)
            return result.scalars().all()
