"""
file_worker.py — Legacy/File-based Adapter for Slave Agent.
Allows running the new modular Slave Agent components (TestHarness, BranchManager, Registry)
with the file-based queue system used in end-to-end tests.
"""

import os
import sys
import json
import shutil
import time
import logging
import asyncio
from typing import Optional, Tuple
from datetime import datetime

# Ensure project root is in path
sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import requests
from spectre.common.schemas import Task, TaskStatus, TaskAssignment, TaskType, TaskPriority, TaskSubmission, UnitTestResult, StaticAnalysisResult
from spectre.slave.worker import FeatureBranchManager, TestHarness, generate_artifact, generate_test
from spectre.slave.artifact_registry import ArtifactRegistry# ... imports ...

logger = logging.getLogger("slave-agent-file")
logging.basicConfig(level=logging.INFO)

class FileSlaveAgent:
    # ... init ...
    def __init__(self, worker_id: str, data_dir: str = "data"):
        self.worker_id = worker_id
        self.data_dir = data_dir
        self.master_url = os.environ.get("MASTER_URL", "http://localhost:8000")
        self.tasks_dir = os.path.join(data_dir, "tasks")
        self.queue_dir = os.path.join(self.tasks_dir, "queue")
        self.processing_dir = os.path.join(self.tasks_dir, "processing")
        self.verification_dir = os.path.join(self.tasks_dir, "verification")
        
        # Initialize new components
        # Using a local registry dir inside data_dir
        registry_dir = os.path.join(data_dir, "registry")
        self.branch_mgr = FeatureBranchManager(branches_dir=os.path.join(data_dir, "branches"))
        self.harness = TestHarness()
        self.registry = ArtifactRegistry(registry_dir=registry_dir)
        
        # Artifacts dir is separate from registry in the file-based flow (for Verifier to pick up)
        # But ArtifactPublisher stores in registry. We might need to copy out for Verifier.
        self.artifacts_export_dir = os.path.join(data_dir, "artifacts")

        for d in [self.queue_dir, self.processing_dir, self.verification_dir, self.artifacts_export_dir]:
            os.makedirs(d, exist_ok=True)

    def fetch_task(self) -> Optional[Tuple[Task, str]]:
        """Atomically move the first queued task to processing."""
        tasks = sorted(f for f in os.listdir(self.queue_dir) if f.endswith(".json"))
        if not tasks:
            return None

        task_file = tasks[0]
        src = os.path.join(self.queue_dir, task_file)
        dst = os.path.join(self.processing_dir, task_file)

        try:
            shutil.move(src, dst)
            with open(dst, "r") as f:
                task_data = json.load(f)

            task = Task(**task_data)
            task.status = TaskStatus.ASSIGNED
            task.assigned_to = self.worker_id
            task.updated_at = datetime.now().isoformat()

            self._write_task(task, dst)
            logger.info(f"[{self.worker_id}] Picked up task {task.task_id}: {task.description}")
            return task, dst
        except Exception as e:
            logger.error(f"[{self.worker_id}] Failed to pick task: {e}")
            return None

    def execute_task(self, task: Task, file_path: str):
        """Execute task using new components."""
        task.status = TaskStatus.IN_PROGRESS
        self._write_task(task, file_path)

        # Map generic Task to TaskAssignment
        task_assignment = TaskAssignment(
            trace_id=task.trace_id,
            task_id=task.task_id,
            project=task.project,
            module=task.module,
            domain=task.domain,
            type=TaskType(task.type) if task.type in [e.value for e in TaskType] else TaskType.FEATURE,
            priority=TaskPriority(task.priority) if task.priority in [e.value for e in TaskPriority] else TaskPriority.MEDIUM,
            estimated_time_seconds=int(task.estimated_time_seconds) if task.estimated_time_seconds else 3600,
            complexity_score=int(task.complexity_score) if task.complexity_score else 10,
            base_branch=task.base_branch,
            acceptance_criteria=task.acceptance_criteria,
            env={}, # simplified
            assigned_to=self.worker_id,
            status=TaskStatus.IN_PROGRESS
        )

        # 1. Branch
        branch_name = self.branch_mgr.create_branch(task.task_id, task.module, task.base_branch)
        
        # 2. Generate Artifact
        artifact_filename = f"{task.task_id}.py"
        artifact_path = os.path.join(self.artifacts_export_dir, artifact_filename)
        generate_artifact(task_assignment, artifact_path)
        
        # 2b. Generate Test File (for Harness)
        tests_dir = os.path.join(self.artifacts_export_dir, "tests")
        test_path = os.path.join(tests_dir, "test_artifact.py")
        generate_test(task_assignment, artifact_path, test_path)

        # 3. Test Harness
        result = self.harness.run(artifact_path, test_path=test_path)
        logger.info(f"[{self.worker_id}] Test harness result: {result.summary}")
        
        # 4. Commit and Publish
        self.branch_mgr.commit_artifact(artifact_path, task.task_id, branch_name)
        pub_result = self.registry.publish(
            task.task_id, task.project, task.module, task.domain, branch_name, task.acceptance_criteria,
            artifact_content=open(artifact_path).read()
        )
        
        # 5. Submit to Master API
        submission = TaskSubmission(
            trace_id=task.trace_id,
            task_id=task.task_id,
            status=TaskStatus.SUBMITTED,
            artifact_ref=pub_result["artifact_ref"],
            artifact_path=os.path.abspath(artifact_path), # Use absolute path for local verifier
            branch=branch_name,
            unit_test=UnitTestResult(
                passed=1 if result.passed else 0,
                failed=0 if result.passed else 1,
                coverage=result.coverage_pct
            ),
            static_analysis=StaticAnalysisResult(
                issues=len([s for s in result.stages if not s.passed]),
                max_severity="low"
            ),
            notes=f"Implemented {task.module}. Tests passed: {result.passed}."
        )
        
        try:
            resp = requests.post(f"{self.master_url}/tasks/{task.task_id}/submit", json=submission.model_dump())
            resp.raise_for_status()
            logger.info(f"[{self.worker_id}] Successfully submitted task {task.task_id} to Master API.")
        except Exception as e:
            logger.error(f"[{self.worker_id}] Failed to submit task {task.task_id} to API: {e}")

        # Update local file status just for tracking
        task.status = TaskStatus.SUBMITTED
        task.updated_at = datetime.now().isoformat()
        self._write_task(task, file_path)
        
        # Move to verification (optional, mainly for cleanup or debug)
        final_path = os.path.join(self.verification_dir, os.path.basename(file_path))
        shutil.move(file_path, final_path)

    def _write_task(self, task: Task, path: str):
        with open(path, "w") as f:
            f.write(task.model_dump_json(indent=2))

    def run(self):
        logger.info(f"[{self.worker_id}] Online (File Mode). Polling for tasks...")
        while True:
            result = self.fetch_task()
            if result:
                task, path = result
                self.execute_task(task, path)
            else:
                time.sleep(3)
