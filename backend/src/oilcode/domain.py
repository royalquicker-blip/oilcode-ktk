from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Role(StrEnum):
    OPERATOR = "operator"
    FIELD_OPERATOR = "field_operator"
    INSTRUCTOR = "instructor"
    ADMIN = "admin"
    AUDITOR = "auditor"
    MAINTENANCE = "maintenance"
    METHODOLOGIST = "methodologist"


class ScenarioKind(StrEnum):
    NORMAL = "normal"
    EMERGENCY = "emergency"


class SessionStatus(StrEnum):
    CREATED = "created"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"


class TrainingMode(StrEnum):
    TRAINING = "training"
    COMBAT = "combat"


class CompletionReason(StrEnum):
    SUCCESS = "success"
    CRITICAL_ACTION = "critical_action"
    TIMEOUT = "timeout"
    INSTRUCTOR = "instructor"


class ProcessState(BaseModel):
    elapsed_s: float = 0.0
    feed_flow_m3_h: float = 1000.0
    wash_water_pct: float = 5.0
    demulsifier_pct: float = 100.0
    elou_in_temp_c: float = 125.0
    elou_out_water_pct: float = 0.10
    elou_out_salt_mg_l: float = 3.0
    interface_level_pct: float = 50.0
    desalter_voltage_pct: float = 100.0
    furnace_out_temp_c: float = 345.0
    furnace_fuel_pct: float = 60.0
    column_pressure_bar: float = 2.4
    column_bottom_level_pct: float = 50.0
    crude_density_kg_m3: float = 850.0
    crude_water_pct: float = 0.5
    crude_salt_mg_l: float = 100.0
    crude_sulfur_pct: float = 1.5
    crude_light_fraction_pct: float = 30.0
    valuable_product_yield_pct: float = 68.0
    product_quality_index: float = 100.0
    fuel_energy_kwh: float = 0.0
    steam_consumption_t: float = 0.0
    electricity_kwh: float = 0.0
    product_loss_t: float = 0.0
    operating_cost_rub: float = 0.0
    cooling_pct: float = 100.0
    steam_pct: float = 100.0
    instrument_air_pct: float = 100.0
    electrical_power: bool = True
    feed_pump_running: bool = True
    backup_pump_running: bool = False
    ventilation_running: bool = True
    furnace_trip: bool = False
    emergency_shutdown: bool = False
    scenario_triggered: bool = False
    alarms: list[str] = Field(default_factory=list)

    @field_validator("*", mode="after")
    @classmethod
    def reject_non_finite(cls, value: Any) -> Any:
        if isinstance(value, float) and (value != value or value in (float("inf"), float("-inf"))):
            raise ValueError("process state values must be finite")
        return value


class FeedstockProfile(BaseModel):
    name: str = Field(default="Базовая нефть", min_length=2, max_length=120)
    density_kg_m3: float = Field(default=850, ge=700, le=1050)
    water_pct: float = Field(default=0.5, ge=0, le=10)
    salt_mg_l: float = Field(default=100, ge=0, le=5000)
    sulfur_pct: float = Field(default=1.5, ge=0, le=8)
    light_fraction_pct: float = Field(default=30, ge=5, le=70)


class Disturbance(BaseModel):
    at_s: float = Field(ge=0)
    type: str
    magnitude: float | bool | None = None


class ExpectedAction(BaseModel):
    action: str
    max_delay_s: float = Field(default=120, gt=0)
    competency: str = "process_control"
    rationale: str
    direction: Literal["increase", "decrease"] | None = None
    min_value: float | None = None
    max_value: float | None = None


class Scenario(BaseModel):
    id: str
    title: str
    kind: ScenarioKind
    description: str
    initial_overrides: dict[str, float | bool] = Field(default_factory=dict)
    disturbances: list[Disturbance] = Field(default_factory=list)
    expected_actions: list[ExpectedAction]
    forbidden_actions: list[str] = Field(default_factory=list)
    success_conditions: dict[str, float | bool] = Field(default_factory=dict)
    source_ref: str
    tags: list[str] = Field(default_factory=list)


class OperatorCommand(BaseModel):
    action: str
    value: float | bool | None = None
    actor_id: str = "operator"
    actor_role: Role = Role.OPERATOR


class SimulationStepRequest(BaseModel):
    scenario: Scenario
    state: ProcessState
    dt_s: float = Field(default=0.5, gt=0, le=2)
    commands: list[OperatorCommand] = Field(default_factory=list)


class SimulationStepResponse(BaseModel):
    state: ProcessState
    emitted_events: list[str] = Field(default_factory=list)
    model_version: str = "mifi-elou-avt-1"


class SessionEvent(BaseModel):
    at_s: float = Field(ge=0)
    action: str
    actor_id: str
    actor_role: Role
    value: float | bool | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class TelemetryPoint(BaseModel):
    at_s: float = Field(ge=0)
    values: dict[str, float] = Field(default_factory=dict)
    alarms: list[str] = Field(default_factory=list)


class AssessmentRequest(BaseModel):
    scenario: Scenario
    final_state: ProcessState
    events: list[SessionEvent]
    telemetry: list[TelemetryPoint] = Field(default_factory=list)


class CompetencyScore(BaseModel):
    competency: str
    score: float = Field(ge=0, le=100)


class PerformanceMetrics(BaseModel):
    detection_time_s: float | None = Field(default=None, ge=0)
    recovery_time_s: float | None = Field(default=None, ge=0)
    missed_actions: int = Field(default=0, ge=0)
    incorrect_actions: int = Field(default=0, ge=0)
    unnecessary_actions: int = Field(default=0, ge=0)
    alarm_count: int = Field(default=0, ge=0)
    deviation_integral: float = Field(default=0, ge=0)
    product_loss_t: float = Field(default=0, ge=0)
    extra_energy_kwh: float = Field(default=0, ge=0)
    safety_risk_points: float = Field(default=0, ge=0)
    fuel_overuse_pct: float = 0.0


class AssessmentReport(BaseModel):
    total_score: float = Field(ge=0, le=100)
    ready: bool
    detected_errors: list[str]
    feedback: list[str]
    competencies: list[CompetencyScore]
    performance_metrics: PerformanceMetrics = Field(default_factory=PerformanceMetrics)
    recommended_scenario_id: str | None = None
    assessor_version: str = "operator-performance-3"


class CommandFeedback(BaseModel):
    action: str
    accepted: bool = True
    message: str
    effects: list[str] = Field(default_factory=list)
    next_hint: str | None = None
    at_s: float = Field(ge=0)


class AIEventEvidence(BaseModel):
    at_s: float = Field(ge=0)
    action: str
    value: float | bool | None = None


class AIExpectedActionEvidence(BaseModel):
    action: str
    rationale: str
    max_delay_s: float = Field(gt=0)


class ExplainOperatorErrorRequest(BaseModel):
    request_id: UUID = Field(default_factory=uuid4)
    task_type: Literal["explain_operator_error"] = "explain_operator_error"
    task_version: str = "1.0"
    session_id: UUID
    scenario_id: str
    scenario_title: str
    scenario_source_ref: str
    model_version: str = "mifi-elou-avt-1"
    assessor_version: str
    errors: list[str] = Field(min_length=1)
    assessor_feedback: list[str] = Field(default_factory=list)
    timeline: list[AIEventEvidence] = Field(default_factory=list)
    expected_actions: list[AIExpectedActionEvidence] = Field(default_factory=list)
    performance_metrics: PerformanceMetrics = Field(default_factory=PerformanceMetrics)
    locale: Literal["ru-RU"] = "ru-RU"


class AIEvidenceLink(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_id: str
    fact: str


class AIExplanationContent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str = Field(min_length=1, max_length=1200)
    consequences: list[str] = Field(min_length=1, max_length=5)
    correct_sequence: list[str] = Field(min_length=1, max_length=12)
    evidence: list[AIEvidenceLink] = Field(min_length=1, max_length=12)
    confidence: float = Field(ge=0, le=1)


class AIExplanation(AIExplanationContent):
    request_id: UUID
    task_type: Literal["explain_operator_error"] = "explain_operator_error"
    provider: Literal["llm", "deterministic_fallback"]
    model_alias: str
    policy_version: str = "explain-operator-error@1"


class TrainingQuestionRequest(BaseModel):
    request_id: UUID = Field(default_factory=uuid4)
    task_type: Literal["answer_training_question"] = "answer_training_question"
    question: str = Field(min_length=3, max_length=1200)
    session_id: UUID | None = None
    scenario_id: str | None = None
    current_state: ProcessState | None = None
    timeline: list[AIEventEvidence] = Field(default_factory=list)
    knowledge: list[AIEvidenceLink] = Field(min_length=1, max_length=12)
    forecast_context: list[dict[str, Any]] = Field(default_factory=list, max_length=12)
    optimization_context: dict[str, Any] = Field(default_factory=dict)
    locale: Literal["ru-RU"] = "ru-RU"


class TrainingAnswerContent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer: str = Field(min_length=1, max_length=3000)
    evidence: list[AIEvidenceLink] = Field(min_length=1, max_length=12)
    follow_up: list[str] = Field(default_factory=list, max_length=4)
    confidence: float = Field(ge=0, le=1)


class TrainingAnswer(TrainingAnswerContent):
    request_id: UUID
    task_type: Literal["answer_training_question"] = "answer_training_question"
    provider: Literal["llm", "deterministic_fallback"]
    model_alias: str
    policy_version: str = "answer-training-question@1"


class KnowledgeDocumentRequest(BaseModel):
    source_id: str = Field(pattern=r"^[a-zA-Z0-9:._/-]{3,160}$")
    title: str = Field(min_length=3, max_length=240)
    text: str = Field(min_length=20, max_length=50_000)


class KnowledgeDocument(KnowledgeDocumentRequest):
    id: UUID = Field(default_factory=uuid4)
    created_by: str
    approved: bool = False
    approved_by: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ScenarioDifficulty(StrEnum):
    JUNIOR = "junior"
    MIDDLE = "middle"
    EXPERIENCED = "experienced"


class ScenarioDraftRequest(BaseModel):
    incident_description: str = Field(min_length=10, max_length=3000)
    difficulty: ScenarioDifficulty
    source_refs: list[str] = Field(min_length=1, max_length=12)
    target_competencies: list[str] = Field(default_factory=list, max_length=8)
    fault_count: int = Field(default=1, ge=1, le=4)


class ScenarioDraftAIRequest(ScenarioDraftRequest):
    request_id: UUID = Field(default_factory=uuid4)
    task_type: Literal["draft_scenario"] = "draft_scenario"
    allowed_actions: list[str]
    allowed_disturbances: list[str]


class ScenarioDraftContent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=3, max_length=160)
    description: str = Field(min_length=10, max_length=1200)
    kind: ScenarioKind = ScenarioKind.EMERGENCY
    disturbances: list[Disturbance] = Field(min_length=1, max_length=4)
    expected_actions: list[ExpectedAction] = Field(min_length=1, max_length=12)
    forbidden_actions: list[str] = Field(default_factory=list, max_length=12)
    success_conditions: dict[str, float | bool] = Field(default_factory=dict)
    tags: list[str] = Field(default_factory=list, max_length=12)
    rationale: str = Field(min_length=3, max_length=1200)


class ScenarioDraftAIResponse(BaseModel):
    request_id: UUID
    task_type: Literal["draft_scenario"] = "draft_scenario"
    content: ScenarioDraftContent
    provider: Literal["llm", "deterministic_fallback"]
    model_alias: str
    policy_version: str = "draft-scenario@1"


class ScenarioDraftStatus(StrEnum):
    DRAFT = "draft"
    REVIEW = "review"
    APPROVED = "approved"
    REJECTED = "rejected"


class ScenarioDraft(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    created_by: str
    request: ScenarioDraftRequest
    content: ScenarioDraftContent
    status: ScenarioDraftStatus = ScenarioDraftStatus.REVIEW
    approvals: list[str] = Field(default_factory=list)
    provider: Literal["llm", "deterministic_fallback"]
    model_alias: str
    policy_version: str = "draft-scenario@1"
    validation_errors: list[str] = Field(default_factory=list)
    published_scenario: Scenario | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ScenarioDraftApproval(BaseModel):
    approve: bool = True


class ScenarioRecommendation(BaseModel):
    scenario_id: str
    score: float = Field(ge=0, le=100)
    reasons: list[str]


class CompetencyProfileItem(BaseModel):
    competency: str
    score: float = Field(ge=0, le=100)
    attempts: int = Field(ge=0)
    trend: Literal["improving", "stable", "declining", "insufficient_data"]


class LearningProfile(BaseModel):
    trainee_id: str
    sessions_completed: int = Field(ge=0)
    overall_score: float = Field(ge=0, le=100)
    competencies: list[CompetencyProfileItem]
    weak_competencies: list[str]
    recommendations: list[ScenarioRecommendation]
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class OperatingRecommendation(BaseModel):
    feed_flow_m3_h: float
    furnace_fuel_pct: float
    wash_water_pct: float
    demulsifier_pct: float
    predicted_yield_pct: float
    predicted_quality_index: float
    predicted_cost_rub_h: float
    safe: bool
    explanation: list[str]


class ForecastItem(BaseModel):
    parameter: str
    current_value: float
    predicted_value: float
    limit: float
    horizon_s: float = Field(gt=0)
    time_to_limit_s: float | None = Field(default=None, ge=0)
    probability: float = Field(ge=0, le=1)
    severity: Literal["info", "warning", "critical"]
    evidence: list[str]


class EarlyWarningReport(BaseModel):
    session_id: UUID
    generated_at_s: float = Field(ge=0)
    horizon_s: float = Field(gt=0)
    warnings: list[ForecastItem]


class TrainingSession(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    scenario_id: str
    trainee_id: str
    instructor_id: str
    mode: TrainingMode = TrainingMode.TRAINING
    status: SessionStatus = SessionStatus.CREATED
    state: ProcessState = Field(default_factory=ProcessState)
    scenario_snapshot: Scenario | None = None
    events: list[SessionEvent] = Field(default_factory=list)
    telemetry: list[TelemetryPoint] = Field(default_factory=list)
    assessment_report: AssessmentReport | None = None
    command_feedback: CommandFeedback | None = None
    completion_reason: CompletionReason | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class LoginRequest(BaseModel):
    username: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"  # noqa: S105
    must_change_password: bool = False


class User(BaseModel):
    username: str
    roles: list[Role]
    full_name: str = ""
    must_change_password: bool = False


class UserAccount(BaseModel):
    username: str = Field(pattern=r"^[a-zA-Z0-9._-]{3,64}$")
    full_name: str = Field(min_length=2, max_length=120)
    roles: list[Role] = Field(min_length=1)
    active: bool = True
    identity_provider: Literal["local", "keycloak"] = "local"
    external_id: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    must_change_password: bool = False


class StoredUserAccount(UserAccount):
    password_hash: str = ""


class CreateUserRequest(BaseModel):
    username: str = Field(pattern=r"^[a-zA-Z0-9._-]{3,64}$")
    full_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=8, max_length=128)
    roles: list[Role] = Field(min_length=1)

    @field_validator("roles")
    @classmethod
    def unique_roles(cls, roles: list[Role]) -> list[Role]:
        if len(set(roles)) != len(roles):
            raise ValueError("roles must be unique")
        return roles

    @model_validator(mode="after")
    def strong_password(self) -> CreateUserRequest:
        from oilcode.auth import validate_password_strength

        validate_password_strength(self.password, self.username)
        return self


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=128)


class SecurityEventSeverity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class SecurityEvent(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    occurred_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    vendor: str = "OilCode"
    product: str = "OilCode KTK"
    host: str
    event_type: str
    severity: SecurityEventSeverity = SecurityEventSeverity.INFO
    subject: str
    subject_ip: str | None = None
    object: str | None = None
    changed_params: dict[str, Any] = Field(default_factory=dict)
    result: Literal["success", "failure"]
    message: str = ""
