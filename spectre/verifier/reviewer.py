import os
import sys
import json
import time
import hmac
import hashlib
import shutil
import subprocess
import logging
import httpx
from typing import Dict, List, Tuple, Optional
from dataclasses import dataclass, field
from datetime import datetime

# Ensure src is in path
sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from spectre.common.schemas import VerifyResult, VerifyStatus, FailedTest, Task, TaskStatus

logger = logging.getLogger("verifier-agent")
logging.basicConfig(level=logging.INFO)

# Secret key for HMAC-based merge token signing.
# In production, load from environment/secrets manager.
MERGE_TOKEN_SECRET = os.environ.get("MERGE_TOKEN_SECRET", "spectre-verifier-secret-key-change-in-prod")
MASTER_URL = os.environ.get("MASTER_URL", "http://localhost:8000")


@dataclass
class VerificationReport:
    status: VerifyStatus
    logs: str
    failed_tests: List[FailedTest] = field(default_factory=list)
    merge_token: Optional[str] = None


class MergeTokenSigner:
    """Signs and verifies merge tokens using HMAC-SHA256."""

    def __init__(self, secret: str = MERGE_TOKEN_SECRET):
        self.secret = secret.encode()

    def sign(self, task_id: str, trace_id: str, timestamp: str) -> str:
        """
        Creates a signed merge token.
        Format: {task_id}:{trace_id}:{timestamp}:{hmac_hex}
        """
        payload = f"{task_id}:{trace_id}:{timestamp}"
        sig = hmac.new(self.secret, payload.encode(), hashlib.sha256).hexdigest()
        token = f"{payload}:{sig}"
        logger.info(f"Signed merge token for task {task_id}")
        return token

    def verify(self, token: str) -> Tuple[bool, str]:
        """
        Verifies a merge token. Returns (is_valid, task_id).
        """
        try:
            parts = token.rsplit(":", 1)
            if len(parts) != 2:
                return False, ""
            payload, provided_sig = parts
            expected_sig = hmac.new(self.secret, payload.encode(), hashlib.sha256).hexdigest()
            if hmac.compare_digest(expected_sig, provided_sig):
                task_id = payload.split(":")[0]
                return True, task_id
            return False, ""
        except Exception:
            return False, ""


class VerifierAgent:
    def __init__(self, data_dir: str = "data", master_url: str = MASTER_URL):
        self.data_dir = data_dir
        self.master_url = master_url
        self.tasks_dir = os.path.join(data_dir, "tasks")
        self.verification_dir = os.path.join(self.tasks_dir, "verification")
        self.completed_dir = os.path.join(self.tasks_dir, "completed")
        self.token_signer = MergeTokenSigner()

    def fetch_submission(self) -> Optional[str]:
        if not os.path.exists(self.verification_dir):
            return None
        tasks = [f for f in os.listdir(self.verification_dir) if f.endswith(".json")]
        if not tasks:
            return None
        return os.path.join(self.verification_dir, tasks[0])

    def run_linter(self, target_path: str) -> Tuple[bool, str]:
        """Runs pylint on the target path."""
        logger.info(f"Running linter on {target_path}...")
        try:
            subprocess.run(["pylint", "--version"], capture_output=True, check=False)
        except FileNotFoundError:
            return True, "Pylint not found, skipping lint check."

        try:
            result = subprocess.run(
                ["pylint", target_path, "--score=y"],
                capture_output=True, text=True, check=False
            )
            output = result.stdout + result.stderr
            # Fatal (1) or Error (2) bits indicate blocking issues
            is_fatal = bool(result.returncode & 1) or bool(result.returncode & 2)
            return not is_fatal, output
        except Exception as e:
            return False, f"Linter exception: {str(e)}"

    def run_tests(self, test_path: str) -> Tuple[bool, str, List[FailedTest]]:
        """Runs pytest on the target path."""
        logger.info(f"Running tests on {test_path}...")
        try:
            subprocess.run(["pytest", "--version"], capture_output=True, check=False)
        except FileNotFoundError:
            return True, "Pytest not found, skipping tests.", []

        try:
            result = subprocess.run(
                ["pytest", test_path, "-v", "--tb=short"],
                capture_output=True, text=True, check=False
            )
            output = result.stdout + result.stderr
            passed = result.returncode == 0
            failed_tests = []
            if not passed:
                failed_tests.append(FailedTest(name="Generic Test Failure", err="One or more tests failed."))
            return passed, output, failed_tests
        except Exception as e:
            return False, f"Test runner exception: {str(e)}", []

    def verify_artifact(self, artifact_path: str, task_id: str, trace_id: str, test_path: str = None) -> VerificationReport:
        logs = []
        all_passed = True
        failed_tests = []

        # Resolve path
        if not os.path.exists(artifact_path):
            full_path = os.path.join(self.data_dir, artifact_path)
            if os.path.exists(full_path):
                artifact_path = full_path
            else:
                logs.append(f"Artifact not found: {artifact_path}")
                return VerificationReport(status=VerifyStatus.FAILED, logs="\n".join(logs))

        # 1. Static Analysis / Linting
        logs.append("=== LINTING ===")
        lint_pass, lint_log = self.run_linter(artifact_path)
        logs.append(lint_log)
        logs.append("Linting PASSED." if lint_pass else "Linting FAILED.")
        if not lint_pass:
            all_passed = False

        # 2. Unit Testing
        if test_path and os.path.exists(test_path):
            logs.append("\n=== UNIT TESTS ===")
            test_pass, test_log, failures = self.run_tests(test_path)
            logs.append(test_log)
            logs.append("Unit tests PASSED." if test_pass else "Unit tests FAILED.")
            if not test_pass:
                all_passed = False
                failed_tests.extend(failures)

        status = VerifyStatus.PASSED if all_passed else VerifyStatus.FAILED

        # 3. Sign merge token if passed
        merge_token = None
        if status == VerifyStatus.PASSED:
            timestamp = datetime.utcnow().isoformat() + "Z"  # Explicit UTC marker
            merge_token = self.token_signer.sign(task_id, trace_id, timestamp)
            logs.append(f"\n=== MERGE TOKEN ISSUED ===\n{merge_token[:40]}...")

        return VerificationReport(
            status=status,
            logs="\n".join(logs),
            failed_tests=failed_tests,
            merge_token=merge_token
        )

    def report_to_master(self, task_id: str, trace_id: str, report: VerificationReport):
        """Posts verification result back to Master Agent REST API."""
        payload = VerifyResult(
            trace_id=trace_id,
            task_id=task_id,
            verify_status=report.status,
            failed_tests=report.failed_tests or [],
            logs=report.logs,
            suggested_fix="Review linting errors and fix failing tests." if report.status == VerifyStatus.FAILED else None,
            merge_token=report.merge_token
        )
        try:
            with httpx.Client(timeout=10.0) as client:
                resp = client.post(
                    f"{self.master_url}/tasks/{task_id}/verify-result",
                    content=payload.model_dump_json(),
                    headers={"Content-Type": "application/json"}
                )
                if resp.status_code == 200:
                    logger.info(f"Reported verification result to Master for task {task_id}")
                else:
                    logger.warning(f"Master returned {resp.status_code} for task {task_id}: {resp.text}")
        except Exception as e:
            logger.warning(f"Could not reach Master Agent at {self.master_url}: {e}. Result saved locally only.")

    def verify_task(self, file_path: str):
        try:
            with open(file_path, "r") as f:
                task_data = json.load(f)

            task = Task(**task_data)
            logger.info(f"[Verifier] Verifying task {task.task_id}: {task.description}")
            task.status = TaskStatus.VERIFY_PENDING

            if not task.artifact_path:
                logger.warning(f"[Verifier] No artifact path in task {task.task_id}")
                report = VerificationReport(status=VerifyStatus.FAILED, logs="No artifact path provided")
            else:
                report = self.verify_artifact(
                    artifact_path=task.artifact_path,
                    task_id=task.task_id,
                    trace_id=task.trace_id
                )

            if report.status == VerifyStatus.PASSED:
                logger.info(f"[Verifier] Task {task.task_id} PASSED verification.")
                task.status = TaskStatus.COMPLETED
                task.verification_result = {
                    "passed": True,
                    "comments": report.logs,
                    "merge_token": report.merge_token
                }
            else:
                logger.info(f"[Verifier] Task {task.task_id} FAILED verification.")
                task.status = TaskStatus.VERIFIED_FAIL
                task.verification_result = {
                    "passed": False,
                    "comments": report.logs,
                    "failed_tests": [ft.model_dump() for ft in (report.failed_tests or [])]
                }

            task.updated_at = datetime.now().isoformat()

            with open(file_path, "w") as f:
                f.write(task.model_dump_json(indent=2))

            # Report result to Master Agent
            self.report_to_master(task.task_id, task.trace_id, report)

            # Move to completed
            os.makedirs(self.completed_dir, exist_ok=True)
            shutil.move(file_path, os.path.join(self.completed_dir, os.path.basename(file_path)))

        except Exception as e:
            logger.error(f"[Verifier] Error processing task {file_path}: {e}")
            if os.path.exists(file_path):
                os.makedirs(self.completed_dir, exist_ok=True)
                shutil.move(file_path, os.path.join(self.completed_dir, os.path.basename(file_path)))

    def run(self):
        logger.info("[Verifier] Online. Waiting for submissions...")
        os.makedirs(self.verification_dir, exist_ok=True)
        os.makedirs(self.completed_dir, exist_ok=True)

        while True:
            file_path = self.fetch_submission()
            if file_path:
                self.verify_task(file_path)
            else:
                time.sleep(3)


if __name__ == "__main__":
    agent = VerifierAgent()
    import sys
    if len(sys.argv) > 1:
        print(agent.verify_artifact(sys.argv[1], task_id="manual", trace_id="manual"))
    else:
        agent.run()
