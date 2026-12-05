"""
test_harness.py — Configurable Test Harness for the Slave Agent.

Executes a multi-stage quality gate:
1. Syntax Check (AST parsing)
2. Static Analysis (Pylint)
3. Unit Tests (Pytest)
4. Coverage Check
"""

import os
import sys
import logging
import subprocess
import ast
import json
import tempfile
import time
import re
from typing import Tuple, List, Optional
from dataclasses import dataclass

logger = logging.getLogger("slave-agent.test_harness")

@dataclass
class StageResult:
    name: str
    passed: bool
    log: str
    duration_ms: float = 0.0

@dataclass
class TestHarnessResult:
    passed: bool
    stages: List[StageResult]
    tests_passed: int = 0
    tests_failed: int = 0
    coverage_pct: float = 0.0
    summary: str = ""

class TestHarness:
    """
    Executes a multi-stage quality gate for generated artifacts.
    """
    __test__ = False

    def __init__(self, coverage_threshold: float = 70.0):
        self.coverage_threshold = coverage_threshold

    def run(self, artifact_path: str, test_path: Optional[str] = None) -> TestHarnessResult:
        stages = []
        overall_passed = True
        tests_passed = 0
        tests_failed = 0
        coverage = 0.0
        
        artifact_path = os.path.abspath(artifact_path)

        # --- Stage 1: Syntax Check ---
        syntax_stage = self._check_syntax(artifact_path)
        stages.append(syntax_stage)
        if not syntax_stage.passed:
            return TestHarnessResult(False, stages, summary="FAIL — Syntax Error")

        # --- Stage 2: Static Analysis (Pylint) ---
        pylint_stage = self._run_pylint(artifact_path)
        stages.append(pylint_stage)
        # We don't fail hard on pylint for now, just log it.
        # But if we wanted to enforce it: if not pylint_stage.passed: overall_passed = False

        # --- Stage 3: Pytest with coverage ---
        resolved_test_path = test_path or self._find_test_file(artifact_path)
        if resolved_test_path and os.path.exists(resolved_test_path):
            stage, passed_count, failed_count, coverage = self._run_pytest(
                artifact_path, resolved_test_path
            )
            stages.append(stage)
            tests_passed = passed_count
            tests_failed = failed_count
            if not stage.passed:
                overall_passed = False

            # --- Stage 4: Coverage threshold ---
            # Check if previous stage said coverage was skipped
            if "(Coverage skipped" in stage.log:
                stages.append(StageResult("coverage", True, "Skipped (pytest-cov missing)"))
            else:
                cov_stage = self._check_coverage(coverage)
                stages.append(cov_stage)
                if not cov_stage.passed:
                    overall_passed = False
        else:
            logger.warning(f"No test file found for {artifact_path}, skipping pytest.")
            stages.append(StageResult("pytest", True, "No test file found (SKIP)"))

        # Summary
        if overall_passed:
            summary = "PASS"
        else:
            failed_stages = [s.name for s in stages if not s.passed]
            summary = f"FAIL — failed stages: {', '.join(failed_stages)}"

        return TestHarnessResult(
            passed=overall_passed,
            stages=stages,
            tests_passed=tests_passed,
            tests_failed=tests_failed,
            coverage_pct=coverage,
            summary=summary
        )

    def _check_syntax(self, path: str) -> StageResult:
        t0 = time.monotonic()
        try:
            with open(path, "r") as f:
                ast.parse(f.read())
            return StageResult("syntax", True, "Syntax check: PASS", (time.monotonic() - t0) * 1000)
        except Exception as e:
            return StageResult("syntax", False, str(e), (time.monotonic() - t0) * 1000)

    def _run_pylint(self, path: str) -> StageResult:
        t0 = time.monotonic()
        try:
            # Check if pylint is installed first? Assuming yes in requirements.
            cmd = [sys.executable, "-m", "pylint", "--errors-only", path]
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
            elapsed = (time.monotonic() - t0) * 1000
            if result.returncode == 0:
                return StageResult("pylint", True, "Pylint: PASS", elapsed)
            else:
                return StageResult("pylint", True, f"Pylint issues (warn):\n{result.stdout}", elapsed) 
                # Marking PASSED for now as we don't want to block strictly on lint yet
        except Exception as e:
            return StageResult("pylint", True, f"Pylint skipped: {e}", (time.monotonic() - t0) * 1000)

    def _run_pytest(
        self, artifact_path: str, test_path: str
    ) -> Tuple[StageResult, int, int, float]:
        t0 = time.monotonic()
        passed, failed, coverage = 0, 0, 0.0

        # Check if pytest-cov is supported
        cov_supported = self._check_pytest_cov_support()

        cmd = [
            sys.executable, "-m", "pytest",
            test_path,
            "-v",
            "--tb=short",
            "-p", "no:cacheprovider",
            # We set rootdir to artifact dir to avoid picking up project config if any
            f"--rootdir={os.path.dirname(artifact_path)}"
        ]
        
        # Use a temp dir for coverage data
        with tempfile.TemporaryDirectory() as tmpdir:
            env = os.environ.copy()
            report_file = os.path.join(tmpdir, "cov_report.json")
            
            if cov_supported:
                cov_base = os.path.dirname(artifact_path)
                cmd.extend([
                    f"--cov={cov_base}",
                    f"--cov-report=json:{report_file}",
                    "--cov-report=term-missing"
                ])
                env["COVERAGE_FILE"] = os.path.join(tmpdir, ".coverage")

            try:
                result = subprocess.run(
                    cmd, capture_output=True, text=True, timeout=120,
                    env=env
                )
                elapsed = (time.monotonic() - t0) * 1000
                output = result.stdout + result.stderr

                # Parse test counts from pytest output
                passed, failed = self._parse_pytest_counts(output)

                # Parse coverage from JSON report
                if cov_supported and os.path.exists(report_file):
                    coverage = self._parse_coverage_json(report_file)
                elif cov_supported:
                     # Fallback: parse from terminal output
                    coverage = self._parse_coverage_terminal(output)
                else:
                    output += "\n(Coverage skipped: pytest-cov not installed)"

                stage_passed = result.returncode == 0
                return (
                    StageResult("pytest", stage_passed, output[:1500], elapsed),
                    passed, failed, coverage
                )

            except subprocess.TimeoutExpired:
                return StageResult("pytest", False, "Pytest timed out (120s)"), 0, 0, 0.0
            except Exception as e:
                return StageResult("pytest", False, f"Pytest error: {e}"), 0, 0, 0.0

    def _check_coverage(self, coverage_pct: float) -> StageResult:
        if coverage_pct >= self.coverage_threshold:
            return StageResult(
                "coverage", True, f"Coverage {coverage_pct:.1f}% >= threshold {self.coverage_threshold}%"
            )
        return StageResult(
            "coverage", False, f"Coverage {coverage_pct:.1f}% < threshold {self.coverage_threshold}%"
        )

    def _check_pytest_cov_support(self) -> bool:
        """Checks if pytest-cov plugin is active/installed."""
        try:
            # Quick check: run pytest --help and look for --cov
            result = subprocess.run(
                [sys.executable, "-m", "pytest", "--help"],
                capture_output=True, text=True, timeout=10
            )
            return "--cov" in result.stdout
        except Exception:
            return False

    def _find_test_file(self, artifact_path: str) -> Optional[str]:
        directory = os.path.dirname(artifact_path)
        filename = os.path.basename(artifact_path)
        test_filename = f"test_{filename}"
        potential_path = os.path.join(directory, test_filename)
        return potential_path if os.path.exists(potential_path) else None

    def _parse_pytest_counts(self, output: str) -> Tuple[int, int]:
        passed = 0
        failed = 0
        try:
            clean = re.sub(r"\x1b\[[0-9;]*m", "", output)
            m_passed = re.search(r"(\d+)\s+passed", clean)
            if m_passed:
                passed = int(m_passed.group(1))
            
            m_failed = re.search(r"(\d+)\s+failed", clean)
            if m_failed:
                failed = int(m_failed.group(1))
        except Exception:
            pass
        return passed, failed

    def _parse_coverage_json(self, report_path: str) -> float:
        try:
            with open(report_path, "r") as f:
                data = json.load(f)
            return data.get("totals", {}).get("percent_covered", 0.0)
        except Exception:
            return 0.0

    def _parse_coverage_terminal(self, output: str) -> float:
        try:
             # Look for "TOTAL ... 75%"
             lines = output.splitlines()
             for line in reversed(lines):
                 if line.startswith("TOTAL"):
                     parts = line.split()
                     pct = parts[-1].rstrip("%")
                     return float(pct)
        except Exception:
            pass
        return 0.0
