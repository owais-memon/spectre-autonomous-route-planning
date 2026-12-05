from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any
from enum import Enum
import datetime


# --- Enums ---

class TaskType(str, Enum):
    FEATURE = "feature"
    BUGFIX = "bugfix"
    REFACTOR = "refactor"
    TEST = "test"

class TaskPriority(str, Enum):
    P0 = "P0"  # Critical
    P1 = "P1"  # High
    P2 = "P2"  # Medium
    P3 = "P3"  # Low
    # Also support legacy string values
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"

class TaskStatus(str, Enum):
    CREATED = "created"
    ASSIGNED = "assigned"
    IN_PROGRESS = "in_progress"
    SUBMITTED = "submitted"
    VERIFY_PENDING = "verify_pending"
    VERIFIED_MERGED = "verified_merged"
    VERIFIED_FAIL = "verified_fail"
    SCORED = "scored"
    ACCEPTED = "accepted"
    IMPROVEMENT_NEEDED = "improvement_needed"
    COMPLETED = "completed"
    CLOSED = "closed"

class VerifyStatus(str, Enum):
    PASSED = "passed"
    FAILED = "failed"
    PENDING = "pending"


# --- Core Models ---

class Task(BaseModel):
    """Full task model used for file-based queue (legacy worker/verifier)."""
    task_id: str
    trace_id: str
    project: str = "spectre-ai"
    module: str
    domain: str
    type: str  # feature, bugfix, etc.
    priority: TaskPriority = TaskPriority.MEDIUM
    description: Optional[str] = None
    estimated_time_seconds: int = 3600
    complexity_score: int = 10
    base_branch: str = "main"
    acceptance_criteria: List[str] = Field(default_factory=list)
    status: TaskStatus = TaskStatus.CREATED
    assigned_to: Optional[str] = None
    created_at: str = Field(default_factory=lambda: datetime.datetime.now().isoformat())
    updated_at: str = Field(default_factory=lambda: datetime.datetime.now().isoformat())
    artifact_path: Optional[str] = None
    artifact_ref: Optional[str] = None
    verification_result: Optional[Dict[str, Any]] = None

class TaskAssignment(BaseModel):
    """Task assignment model used for RabbitMQ-based queue (master/slave API)."""
    trace_id: str
    task_id: str
    project: str
    module: str
    domain: str
    type: TaskType
    priority: TaskPriority
    estimated_time_seconds: int
    complexity_score: int
    base_branch: str
    acceptance_criteria: List[str]
    env: Dict[str, Any]
    assigned_to: str
    status: TaskStatus = TaskStatus.CREATED

class UnitTestResult(BaseModel):
    passed: int
    failed: int
    coverage: float

class StaticAnalysisResult(BaseModel):
    issues: int
    max_severity: str

class TaskSubmission(BaseModel):
    trace_id: str
    task_id: str
    status: TaskStatus
    artifact_ref: str
    artifact_path: Optional[str] = None  # Local filesystem path to the artifact
    branch: str
    unit_test: UnitTestResult
    static_analysis: StaticAnalysisResult
    notes: Optional[str] = None



# --- Verification Models ---

class FailedTest(BaseModel):
    name: str
    err: str

class VerifyRequest(BaseModel):
    task_id: str
    trace_id: str
    artifact_ref: Optional[str] = None
    artifact_path: Optional[str] = None  # Path to the file to verify
    merge_target: Optional[str] = None
    tests: List[str] = Field(default_factory=list)
    budget: Dict[str, Any] = Field(default_factory=dict)
    test_path: Optional[str] = None  # Path to tests, if any

class VerifyResult(BaseModel):
    trace_id: str
    task_id: str
    verify_status: VerifyStatus
    failed_tests: List[FailedTest] = Field(default_factory=list)
    logs: str = ""
    suggested_fix: Optional[str] = None
    merge_token: Optional[str] = None


# --- Scoring Models ---

class ScoringRequest(BaseModel):
    trace_id: str
    project: str
    commit: str
    scoring_spec: List[str]

class Recommendation(BaseModel):
    module: str
    priority: str
    desc: str

class Scorecard(BaseModel):
    trace_id: str
    score_overall: int
    metrics: Dict[str, float]
    recommendations: List[Recommendation] = Field(default_factory=list)

class TaskCreateRequest(BaseModel):
    project: str
    module: str
    domain: str
    type: TaskType
    priority: TaskPriority
    estimated_time_seconds: int
    complexity_score: int
    base_branch: str
    acceptance_criteria: List[str]
    env: Dict[str, Any]
