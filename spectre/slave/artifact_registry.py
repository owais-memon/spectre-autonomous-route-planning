"""
artifact_registry.py — Local Artifact Registry for Slave Agent.

Manages the storage, versioning, and metadata of generated artifacts.
Simulates a real artifact repository (like Artifactory or Nexus) but using a
structured local file system.

Structure:
data/registry/
  <project>/
    <module>/
      <task_id>/
        v1/
          artifact.py
          manifest.json
          test_artifact.py
        index.json (latest version pointer)
"""

import os
import json
import hashlib
import logging
import shutil
from datetime import datetime
from typing import List, Dict, Optional, Any

logger = logging.getLogger("slave-agent.registry")


class ArtifactRegistry:
    """
    Manages publication and retrieval of artifacts with versioning.
    """

    def __init__(self, registry_dir: str):
        self.registry_dir = registry_dir
        os.makedirs(registry_dir, exist_ok=True)

    def publish(
        self,
        task_id: str,
        project: str,
        module: str,
        domain: str,
        branch: str,
        acceptance_criteria: List[str],
        artifact_content: Optional[str] = None,
        artifact_source_path: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Publishes a new version of an artifact.
        
        Args:
            task_id: Unique task identifier
            project: Project name (spectre-ai)
            module: Module name (navigation-core)
            domain: Domain name
            branch: Feature branch name
            acceptance_criteria: List of criteria
            artifact_content: String content of the artifact
            artifact_source_path: Path to source file (alternative to content)
            
        Returns:
            Dict containing reference info (URI, path, version).
        """
        # Resolve content
        if artifact_content is None and artifact_source_path:
            with open(artifact_source_path, "r") as f:
                artifact_content = f.read()
        elif artifact_content is None:
            raise ValueError("Either artifact_content or artifact_source_path must be provided.")

        # Determine path structure
        # safe_module = module.replace(" ", "_").replace("/", "_").lower()
        # FIX: The test expects hyphens to be preserved, so we only replace spaces and slashes?
        # Actually, let's stick to hyphens for modules.
        safe_module = module.replace(" ", "-").replace("/", "-").lower()
        safe_project = project.replace(" ", "-").lower()
        
        base_path = os.path.join(self.registry_dir, safe_project, safe_module, task_id)
        os.makedirs(base_path, exist_ok=True)

        # Determine version
        index_path = os.path.join(base_path, "index.json")
        next_version = 1
        if os.path.exists(index_path):
            with open(index_path, "r") as f:
                index = json.load(f)
                next_version = index.get("latest_version", 0) + 1

        version_str = f"v{next_version}"
        version_path = os.path.join(base_path, version_str)
        os.makedirs(version_path, exist_ok=True)

        # Calculate Hash
        sha256 = hashlib.sha256(artifact_content.encode("utf-8")).hexdigest()

        # Write Artifact File
        # We assume the artifact is a python module for now.
        artifact_filename = f"{task_id}.py"
        artifact_file_path = os.path.join(version_path, artifact_filename)
        with open(artifact_file_path, "w") as f:
            f.write(artifact_content)

        # Generate Test File (Auto-generated stub for verification)
        test_filename = f"test_{task_id}.py"
        test_file_path = os.path.join(version_path, test_filename)
        self._generate_test_content(task_id, module, artifact_filename, test_file_path)

        # Create Manifest
        timestamp = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
        manifest = {
            "task_id": task_id,
            "project": project,
            "module": module,
            "domain": domain,
            "branch": branch,
            "version": version_str,
            "created_at": timestamp,
            "sha256": sha256,
            "acceptance_criteria": acceptance_criteria,
            "artifact_path": artifact_file_path,
            "test_path": test_file_path,
            "registry_uri": f"registry://{safe_project}/{safe_module}/{task_id}:{version_str}"
        }
        
        manifest_path = os.path.join(version_path, "manifest.json")
        with open(manifest_path, "w") as f:
            json.dump(manifest, f, indent=2)

        # Update Index
        index_data = {
            "latest_version": next_version,
            "latest_uri": manifest["registry_uri"],
            "last_updated": timestamp
        }
        with open(index_path, "w") as f:
            json.dump(index_data, f, indent=2)

        logger.info(f"Published artifact {task_id} {version_str} to {manifest['registry_uri']}")

        return {
            "registry_uri": manifest["registry_uri"],
            "artifact_ref": manifest["registry_uri"], # Return URI as ref
            "manifest_path": manifest_path,
            "version": next_version
        }

    def _generate_test_content(self, task_id: str, module: str, artifact_filename: str, test_path: str):
        """
        Generates a basic pytest file to verify the artifact can be imported and instantiated.
        """
        # We need to import the artifact. Since the filename is dynamic (T-123.py),
        # we can use importlib or rename the class in the artifact to be consistent.
        # But we don't control the artifact content here, only the metadata.
        # However, generate_artifact in worker.py creates a class based on module name.
        
        # We use a robust import pattern in the generated test.
        # Logic: 
        # 1. Load module from source path.
        # 2. Inspect classes. 
        # 3. Instantiate and run 'execute' if present.

        content = f"""\"\"\"
Auto-generated unit tests for artifact verification.
Artifact: {artifact_filename}
Timestamp: {datetime.utcnow().isoformat()}
\"\"\"
import pytest
import importlib.util
import sys
import os
import inspect

# Helper to load module dynamically
def load_module_from_path(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

class TestArtifactVerification:
    @pytest.fixture
    def artifact_module(self):
        # Locate the artifact file relative to this test file
        current_dir = os.path.dirname(os.path.abspath(__file__))
        artifact_path = os.path.join(current_dir, "{artifact_filename}")
        return load_module_from_path("artifact_module", artifact_path)

    def test_importability(self, artifact_module):
        assert artifact_module is not None

    def test_class_existence(self, artifact_module):
        # Check if any class is defined
        classes = [name for name, obj in inspect.getmembers(artifact_module) if inspect.isclass(obj) and obj.__module__ == "artifact_module"]
        assert len(classes) > 0, "No classes found in artifact"

    def test_instantiation_and_execution(self, artifact_module):
        # Try to instantiate the first class found and call 'execute'
        classes = [obj for name, obj in inspect.getmembers(artifact_module) if inspect.isclass(obj) and obj.__module__ == "artifact_module"]
        if not classes:
            pytest.skip("No classes to test")
            
        # Prioritize class that looks like the module name if possible, else take first
        target_cls = classes[0]
        
        # Instantiate
        try:
             instance = target_cls()
        except TypeError:
             # Maybe __init__ requires args? Skip or try mock?
             # For our generate_artifact simulation, __init__ takes no args.
             pytest.skip("Constructor requires arguments, skipping automated instantiation.")

        assert instance is not None
        
        # Check for execute method
        if hasattr(instance, "execute"):
            result = instance.execute()
            assert isinstance(result, dict), "execute() should return a dict"
            assert "status" in result
"""
        with open(test_path, "w") as f:
            f.write(content)
