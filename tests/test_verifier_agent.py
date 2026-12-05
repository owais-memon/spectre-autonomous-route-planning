"""
test_verifier_agent.py — Unit tests for the VerifierAgent.

Tests lint failure detection and successful verification locally.
Uses temp files in the OS temp directory to avoid polluting the project root.
"""
import os
import sys
import tempfile
import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from spectre.verifier.reviewer import VerifierAgent, VerifyStatus


def write_tmp(content: str, suffix: str = ".py") -> str:
    """Writes content to a named temp file and returns the path."""
    fd, path = tempfile.mkstemp(suffix=suffix)
    with os.fdopen(fd, "w") as f:
        f.write(content)
    return path


def test_verifier_lint_failure():
    """A file with a syntax error should fail lint and return FAILED status."""
    agent = VerifierAgent()

    # Intentional syntax error: missing colon after def
    bad_code = "def foo()\n    print('missing colon')\n"
    path = write_tmp(bad_code)

    try:
        report = agent.verify_artifact(
            artifact_path=path,
            task_id="test-lint-fail",
            trace_id="trace-lint-001",
        )
        print(f"\n[Lint Failure Test] Status: {report.status}")
        print(f"Logs (first 80 chars): {report.logs[:80]}…")

        assert report.status == VerifyStatus.FAILED, (
            f"Expected FAILED but got {report.status}. Logs: {report.logs}"
        )
        assert "LINTING" in report.logs
    finally:
        os.unlink(path)


def test_verifier_success():
    """A syntactically valid file with passing tests should produce PASSED status and a merge token."""
    agent = VerifierAgent()

    # Write a simple valid Python module
    good_code = (
        'def add(a, b):\n'
        '    """Return the sum of a and b."""\n'
        '    return a + b\n'
    )
    code_path = write_tmp(good_code)

    # Write a corresponding test file
    test_code = (
        f'import importlib.util, sys\n'
        f'spec = importlib.util.spec_from_file_location("art", r"{code_path}")\n'
        f'mod = importlib.util.module_from_spec(spec)\n'
        f'spec.loader.exec_module(mod)\n\n'
        f'def test_add():\n'
        f'    assert mod.add(1, 2) == 3\n'
    )
    test_path = write_tmp(test_code)

    try:
        report = agent.verify_artifact(
            artifact_path=code_path,
            task_id="test-success-001",
            trace_id="trace-success-001",
            test_path=test_path,
        )
        print(f"\n[Success Test] Status: {report.status}")
        if report.status == VerifyStatus.FAILED:
            print("Logs:", report.logs)

        assert report.status == VerifyStatus.PASSED, (
            f"Expected PASSED but got {report.status}. Logs: {report.logs}"
        )
        assert "Unit tests PASSED" in report.logs
        assert report.merge_token is not None, "Expected a merge token for PASSED result"
    finally:
        os.unlink(code_path)
        os.unlink(test_path)


def test_verifier_missing_artifact():
    """A non-existent artifact path should return FAILED immediately."""
    agent = VerifierAgent()
    report = agent.verify_artifact(
        artifact_path="/nonexistent/path/artifact.py",
        task_id="test-missing",
        trace_id="trace-missing",
    )
    assert report.status == VerifyStatus.FAILED


if __name__ == "__main__":
    test_verifier_lint_failure()
    test_verifier_success()
    test_verifier_missing_artifact()
    print("\nAll Verifier Agent tests passed!")
