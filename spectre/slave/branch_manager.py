"""
branch_manager.py — Feature Branch Manager for Slave Agent.

Simulates git-style feature branch creation per task.
In a real system this would call the git CLI or a Git hosting API (GitHub/GitLab).
Here it maintains a local branch registry (JSON manifest) under data/branches/
so the branch lifecycle is fully traceable without requiring a real git repo.
"""
import os
import json
import logging
import subprocess
from datetime import datetime, timezone
from typing import Optional

logger = logging.getLogger("slave-agent.branch")

BRANCHES_DIR = os.environ.get("BRANCHES_DIR", "data/branches")
GIT_ENABLED = os.environ.get("GIT_ENABLED", "false").lower() == "true"
BASE_BRANCH = "main"


class BranchManager:
    """
    Manages feature branch creation and lifecycle for Slave Agent tasks.

    Branch naming convention: feature/<module>/<task_id>
    Manifest file: data/branches/manifest.json
    """

    def __init__(self, branches_dir: str = BRANCHES_DIR):
        self.branches_dir = branches_dir
        self.manifest_path = os.path.join(branches_dir, "manifest.json")
        os.makedirs(branches_dir, exist_ok=True)
        self._load_manifest()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def create_branch(self, task_id: str, module: str, base_branch: str = BASE_BRANCH) -> str:
        """
        Creates a feature branch for the given task.

        Returns the branch name.
        Raises RuntimeError if branch already exists.
        """
        branch_name = self._branch_name(task_id, module)

        if branch_name in self.manifest:
            logger.warning(f"Branch {branch_name} already exists, reusing.")
            return branch_name

        entry = {
            "task_id": task_id,
            "module": module,
            "branch": branch_name,
            "base": base_branch,
            "status": "open",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "merged_at": None,
        }

        # Attempt real git branch if enabled and inside a repo
        if GIT_ENABLED:
            success = self._git_create_branch(branch_name, base_branch)
            entry["git_backed"] = success
        else:
            entry["git_backed"] = False
            logger.info(f"Git disabled — simulating branch: {branch_name} (base: {base_branch})")

        self.manifest[branch_name] = entry
        self._save_manifest()
        self._write_branch_file(branch_name, entry)

        logger.info(f"Feature branch created: {branch_name}")
        return branch_name

    def commit_artifact(self, artifact_path: str, task_id: str, branch_name: str) -> bool:
        """
        Commits the artifact to the feature branch.
        """
        logger.info(f"Committing {artifact_path} to {branch_name}...")
        
        if GIT_ENABLED:
            try:
                # git add
                subprocess.run(["git", "add", artifact_path], check=True)
                # git commit
                subprocess.run(
                    ["git", "commit", "-m", f"feat: implement task {task_id}"],
                    check=True
                )
                logger.info(f"Git commit successful on {branch_name}")
                return True
            except subprocess.CalledProcessError as e:
                logger.error(f"Git commit failed: {e}")
                return False
        
        # Simulation mode: Just log it
        logger.info(f"[SIMULATION] Committed {artifact_path} with message 'feat: implement task {task_id}'")
        return True

    def mark_merged(self, task_id: str, module: str) -> bool:
        """Marks a branch as merged after successful verification."""
        branch_name = self._branch_name(task_id, module)
        if branch_name not in self.manifest:
            logger.warning(f"Branch {branch_name} not found in manifest.")
            return False

        self.manifest[branch_name]["status"] = "merged"
        self.manifest[branch_name]["merged_at"] = datetime.now(timezone.utc).isoformat()
        self._save_manifest()
        self._write_branch_file(branch_name, self.manifest[branch_name])
        logger.info(f"Branch {branch_name} marked as merged.")
        return True

    def get_branch(self, task_id: str, module: str) -> Optional[dict]:
        """Returns the branch entry for a task, or None if not found."""
        branch_name = self._branch_name(task_id, module)
        return self.manifest.get(branch_name)

    def list_branches(self, status: Optional[str] = None) -> list:
        """Lists all branches, optionally filtered by status."""
        branches = list(self.manifest.values())
        if status:
            branches = [b for b in branches if b["status"] == status]
        return branches

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _branch_name(task_id: str, module: str) -> str:
        safe_module = module.replace(" ", "-").replace("/", "-").lower()
        return f"feature/{safe_module}/{task_id}"

    def _git_create_branch(self, branch_name: str, base_branch: str) -> bool:
        """Attempts to create a real git branch. Returns True on success."""
        try:
            # Fetch latest base branch
            subprocess.run(
                ["git", "fetch", "origin", base_branch],
                capture_output=True, timeout=15
            )
            # Create and checkout new branch
            result = subprocess.run(
                ["git", "checkout", "-b", branch_name, f"origin/{base_branch}"],
                capture_output=True, text=True, timeout=15
            )
            if result.returncode == 0:
                logger.info(f"Git branch created: {branch_name}")
                return True
            else:
                logger.warning(f"Git branch creation failed: {result.stderr.strip()}")
                return False
        except Exception as e:
            logger.warning(f"Git operation failed: {e}")
            return False

    def _write_branch_file(self, branch_name: str, entry: dict):
        """Writes a per-branch JSON file for traceability."""
        safe_name = branch_name.replace("/", "__")
        path = os.path.join(self.branches_dir, f"{safe_name}.json")
        with open(path, "w") as f:
            json.dump(entry, f, indent=2)

    def _load_manifest(self):
        if os.path.exists(self.manifest_path):
            with open(self.manifest_path, "r") as f:
                self.manifest = json.load(f)
        else:
            self.manifest = {}

    def _save_manifest(self):
        with open(self.manifest_path, "w") as f:
            json.dump(self.manifest, f, indent=2)
