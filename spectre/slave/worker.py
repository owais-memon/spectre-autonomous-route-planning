"""
worker.py — Aggregator and helper module for Slave Agent.

Re-exports components from specialized modules to match the Slave Agent's
dependency structure in main.py. Also provides the artifact generation logic.
"""
import os
import logging
from typing import Tuple
from spectre.common.schemas import TaskAssignment

# Re-export components
from spectre.slave.branch_manager import BranchManager as FeatureBranchManager
from spectre.slave.test_harness import TestHarness
from spectre.slave.artifact_registry import ArtifactRegistry

logger = logging.getLogger(__name__)

class ArtifactPublisher:
    """
    Adapter for ArtifactRegistry to match the simpler signature used in main.py.
    """
    def __init__(self, registry_dir: str):
        self.registry = ArtifactRegistry(registry_dir)

    def publish(self, artifact_path: str, task_id: str, module: str) -> Tuple[str, str]:
        """
        Publishes the artifact from the given path.
        Adapts (path, id, module) -> registry.publish(...)
        """
        # Read content from file
        try:
            with open(artifact_path, "r") as f:
                content = f.read()
        except Exception as e:
            logger.error(f"Failed to read artifact at {artifact_path}: {e}")
            raise

        # Infer missing fields or use defaults
        result = self.registry.publish(
            task_id=task_id,
            project="spectre-ai",  # Default
            module=module,
            domain="unknown",      # Default
            branch=f"feature/{task_id}",
            acceptance_criteria=[],
            artifact_content=content
        )
        
        return result["manifest_path"], result["artifact_ref"]

# Helper for artifact generation
def generate_artifact(task: TaskAssignment, filepath: str):
    """
    Generates a syntactically valid python artifact for the given task.
    This simulates the 'coding' part of the agent.
    """
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    
    module_name = task.module.replace("-", "_")
    class_name = "".join(x.title() for x in module_name.split("_"))
    
    content = f"""\"\"\"
Artifact for Task {task.task_id}
Module: {task.module}
Domain: {task.domain}
\"\"\"
import logging

logger = logging.getLogger(__name__)

class {class_name}:
    \"\"\"
    Implementation for {task.module}.
    \"\"\"
    def __init__(self):
        self.task_id = "{task.task_id}"
        
    def execute(self) -> dict:
        logger.info("Executing {task.module} logic...")
        return {{"status": "ok", "data": "processed"}}

def main():
    agent = {class_name}()
    print(agent.execute())

if __name__ == "__main__":
    main()
"""
    with open(filepath, "w") as f:
        f.write(content)

def generate_test(task: TaskAssignment, artifact_path: str, test_path: str):
    """
    Generates a unit test for the artifact.
    """
    os.makedirs(os.path.dirname(test_path), exist_ok=True)
    
    # We need to calculate the class name same as generate_artifact
    module_name = task.module.replace("-", "_")
    class_name = "".join(x.title() for x in module_name.split("_"))
    artifact_filename = os.path.basename(artifact_path)
    
    content = f"""\"\"\"
Auto-generated unit tests for {task.task_id}
\"\"\"
import pytest
import importlib.util
import os
import sys

# Add artifact dir to sys.path
sys.path.append(os.path.dirname(r"{os.path.abspath(artifact_path)}"))

def load_module_from_path(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

@pytest.fixture
def artifact_module():
    artifact_path = r"{os.path.abspath(artifact_path)}"
    return load_module_from_path("artifact_module", artifact_path)

def test_class_structure(artifact_module):
    assert hasattr(artifact_module, "{class_name}")
    cls = getattr(artifact_module, "{class_name}")
    assert hasattr(cls, "execute")

def test_execution(artifact_module):
    cls = getattr(artifact_module, "{class_name}")
    instance = cls()
    result = instance.execute()
    assert isinstance(result, dict)
    assert result.get("status") == "ok"
"""
    with open(test_path, "w") as f:
        f.write(content)
