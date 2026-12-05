"""
simple_worker.py — Self-contained Slave Agent for E2E testing to avoid import issues.
"""
import os
import logging
import json
import shutil
import time
from datetime import datetime
from typing import Tuple, Optional, Dict
from spectre.common.schemas import Task, TaskStatus

logger = logging.getLogger(__name__)

class FeatureBranchManager:
    """Manages Git feature branch creation for tasks."""
    def __init__(self, repo_root: str = "."):
        self.repo_root = repo_root

    def create_feature_branch(self, task_id: str, base_branch: str = "main") -> Tuple[bool, str]:
        # Mock implementation for E2E test consistency
        return True, f"feature/{task_id}"

    def commit_artifact(self, task_id: str, artifact_path: str, message: str = None) -> Tuple[bool, str]:
        return True, "Mock commit successful"


class ArtifactPublisher:
    """Publishes artifacts to a local registry (filesystem-based)."""
    def __init__(self, registry_dir: str = "data/registry"):
        self.registry_dir = registry_dir
        os.makedirs(registry_dir, exist_ok=True)

    def publish(self, task_id: str, artifact_path: str, content: str) -> Tuple[str, str]:
        """
        Saves artifact content to the registry and returns a registry reference URI.
        """
        artifact_name = f"{task_id}.py"
        dest_path = os.path.join(self.registry_dir, artifact_name)
        
        # Ensure directory exists
        os.makedirs(os.path.dirname(dest_path), exist_ok=True)

        with open(dest_path, "w") as f:
            f.write(content)

        ref = f"registry://local/{artifact_name}"
        logger.info(f"Published artifact for {task_id}: {ref}")
        return ref, dest_path


class TestHarness:
    """Runs unit tests against the artifact and returns results."""
    def run_tests(self, test_dir: str = "tests") -> dict:
        # Mock test execution for E2E stability
        return {
            "passed": 10,
            "failed": 0,
            "coverage": 85.0,
            "output": "All tests passed (mocked)."
        }


class SlaveAgent:
    def __init__(self, worker_id: str, data_dir: str = "data"):
        self.worker_id = worker_id
        self.data_dir = data_dir
        self.tasks_dir = os.path.join(data_dir, "tasks")
        self.queue_dir = os.path.join(self.tasks_dir, "queue")
        self.processing_dir = os.path.join(self.tasks_dir, "processing")
        self.verification_dir = os.path.join(self.tasks_dir, "verification")

        self.branch_manager = FeatureBranchManager()
        self.artifact_publisher = ArtifactPublisher(registry_dir=os.path.join(data_dir, "registry"))
        self.test_harness = TestHarness()

    def fetch_task(self):
        if not os.path.exists(self.queue_dir):
            return None
        tasks = [f for f in os.listdir(self.queue_dir) if f.endswith(".json")]
        if not tasks:
            return None

        task_file = tasks[0]
        src = os.path.join(self.queue_dir, task_file)
        dst = os.path.join(self.processing_dir, task_file)

        try:
            os.makedirs(self.processing_dir, exist_ok=True)
            shutil.move(src, dst)
            with open(dst, "r") as f:
                task_data = json.load(f)

            task = Task(**task_data)
            task.status = TaskStatus.ASSIGNED
            task.assigned_to = self.worker_id
            task.updated_at = datetime.now().isoformat()

            with open(dst, "w") as f:
                f.write(task.model_dump_json(indent=2))

            logger.info(f"[{self.worker_id}] Picked up task {task.task_id}")
            return task, dst
        except Exception as e:
            logger.error(f"[{self.worker_id}] Failed to pick task: {e}")
            return None

    def execute_task(self, task: Task, file_path: str):
        logger.info(f"[{self.worker_id}] Executing task {task.task_id}")
        task.status = TaskStatus.IN_PROGRESS
        
        # 1. Create content
        artifact_content = f"""
def solution():
    print("Executing task: {task.task_id}")
"""
        # 2. Publish
        artifact_ref, artifact_local_path = self.artifact_publisher.publish(
            task_id=task.task_id,
            artifact_path=f"artifacts/{task.task_id}.py",
            content=artifact_content
        )
        task.artifact_path = artifact_local_path
        task.artifact_ref = artifact_ref
        
        # 3. Commit (mock)
        self.branch_manager.commit_artifact(task.task_id, artifact_local_path)
        
        # 4. Test (mock)
        results = self.test_harness.run_tests()
        
        # 5. Submit
        task.status = TaskStatus.SUBMITTED
        task.updated_at = datetime.now().isoformat()
        
        # Populate TaskSubmission-like fields in verification_result
        task.verification_result = {
            "unit_test": results,
            "artifact_ref": artifact_ref,
            "branch": f"feature/{task.task_id}"
        }

        with open(file_path, "w") as f:
            f.write(task.model_dump_json(indent=2))

        # Move to verification
        os.makedirs(self.verification_dir, exist_ok=True)
        final_path = os.path.join(self.verification_dir, os.path.basename(file_path))
        shutil.move(file_path, final_path)
        logger.info(f"[{self.worker_id}] Task {task.task_id} submitted for verification.")
