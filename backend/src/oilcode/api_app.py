from __future__ import annotations

import asyncio
import logging
import socket
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated
from uuid import UUID

from fastapi import (
    Depends,
    FastAPI,
    Header,
    HTTPException,
    Request,
    Response,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from pydantic import BaseModel, Field

from oilcode.analytics import (
    build_learning_profile,
    early_warning,
    optimize_operating_mode,
    telemetry_point,
)
from oilcode.auth import AuthManager, UserRecord, build_authenticator, hash_password
from oilcode.clients import AIClient, AssessorClient, SimClient
from oilcode.config import Settings
from oilcode.domain import (
    AIEventEvidence,
    AIExpectedActionEvidence,
    AIExplanation,
    AssessmentReport,
    ChangePasswordRequest,
    CompletionReason,
    CreateUserRequest,
    EarlyWarningReport,
    ExplainOperatorErrorRequest,
    FeedstockProfile,
    KnowledgeDocument,
    KnowledgeDocumentRequest,
    LearningProfile,
    LoginRequest,
    OperatingRecommendation,
    OperatorCommand,
    Role,
    Scenario,
    ScenarioDraft,
    ScenarioDraftAIRequest,
    ScenarioDraftApproval,
    ScenarioDraftRequest,
    ScenarioDraftStatus,
    SecurityEvent,
    SecurityEventSeverity,
    SessionEvent,
    SessionStatus,
    SimulationStepRequest,
    StoredUserAccount,
    TokenResponse,
    TrainingAnswer,
    TrainingMode,
    TrainingQuestionRequest,
    TrainingSession,
    User,
    UserAccount,
)
from oilcode.keycloak_admin import (
    KeycloakAdminClient,
    KeycloakAdminError,
    KeycloakConflictError,
)
from oilcode.knowledge import retrieve_knowledge
from oilcode.scenarios import (
    all_scenarios,
    initial_state,
    register_scenario,
    scenario_by_id,
)
from oilcode.session_runtime import SessionRuntime, automatic_completion_reason
from oilcode.simulation import SUPPORTED_ACTIONS, SUPPORTED_DISTURBANCES, simulate_step
from oilcode.store import MemoryStore, RedisStore, SessionStore

logger = logging.getLogger(__name__)
_HOST = socket.gethostname()

settings = Settings()
settings.validate()
auth = build_authenticator(settings)
store: SessionStore = (
    MemoryStore()
    if settings.redis_url == "memory://"
    else RedisStore(settings.redis_url, settings.database_url)
)
sim_client = SimClient(settings.sim_engine_url)
assessor_client = AssessorClient(settings.assessor_url)
ai_client = AIClient(settings.ai_orchestrator_url, settings.llm_model_alias)
keycloak_admin = KeycloakAdminClient.from_settings(settings)
runtime = SessionRuntime(store, sim_client, assessor_client, settings.tick_interval_s)

# Kept as a module alias for compatibility with existing integrations and tests.
_automatic_completion_reason = automatic_completion_reason


@asynccontextmanager
async def lifespan(_: FastAPI):
    await store.start()
    if isinstance(auth, AuthManager):
        for bootstrap in list(auth.users.values()):
            persisted = await store.get_user(bootstrap.username)
            if persisted is None:
                persisted = StoredUserAccount(
                    username=bootstrap.username,
                    full_name=bootstrap.full_name,
                    password_hash=bootstrap.password_hash,
                    roles=bootstrap.roles,
                    active=bootstrap.active,
                )
                await store.upsert_user(persisted)
            auth.upsert_record(
                UserRecord(
                    username=persisted.username,
                    full_name=persisted.full_name,
                    password_hash=persisted.password_hash,
                    roles=persisted.roles,
                    active=persisted.active,
                    must_change_password=persisted.must_change_password,
                )
            )
        for persisted in await store.list_users():
            auth.upsert_record(
                UserRecord(
                    username=persisted.username,
                    full_name=persisted.full_name,
                    password_hash=persisted.password_hash,
                    roles=persisted.roles,
                    active=persisted.active,
                    must_change_password=persisted.must_change_password,
                )
            )
    for draft in await store.list_scenario_drafts():
        if draft.status == ScenarioDraftStatus.APPROVED and draft.published_scenario:
            register_scenario(draft.published_scenario)
    yield
    await store.close()


app = FastAPI(title="OilCode Training API", version="0.1.0", lifespan=lifespan)


class CreateSessionRequest(BaseModel):
    scenario_id: str
    trainee_id: str
    mode: TrainingMode = TrainingMode.COMBAT
    feedstock: FeedstockProfile | None = None


class SelfTrainingRequest(BaseModel):
    scenario_id: str
    feedstock: FeedstockProfile | None = None


class TrainingQuestionInput(BaseModel):
    question: str = Field(min_length=3, max_length=1200)


def _state_for_scenario(scenario: Scenario, feedstock: FeedstockProfile | None = None):
    state = initial_state(scenario)
    if feedstock is None:
        return state
    return state.model_copy(
        update={
            "crude_density_kg_m3": feedstock.density_kg_m3,
            "crude_water_pct": feedstock.water_pct,
            "crude_salt_mg_l": feedstock.salt_mg_l,
            "crude_sulfur_pct": feedstock.sulfur_pct,
            "crude_light_fraction_pct": feedstock.light_fraction_pct,
        }
    )


class ControlRequest(BaseModel):
    status: SessionStatus


def _bearer_token(authorization: str | None) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Bearer token required")
    return authorization.removeprefix("Bearer ").strip()


def _client_ip(request: Request) -> str | None:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else None


async def _record_security_event(
    *,
    event_type: str,
    subject: str,
    result: str,
    message: str,
    subject_ip: str | None = None,
    object_: str | None = None,
    changed_params: dict[str, object] | None = None,
    severity: SecurityEventSeverity = SecurityEventSeverity.INFO,
) -> None:
    event = SecurityEvent(
        host=_HOST,
        event_type=event_type,
        severity=severity,
        subject=subject,
        subject_ip=subject_ip,
        object=object_,
        changed_params=changed_params or {},
        result=result,
        message=message,
    )
    try:
        await store.record_security_event(event)
    except Exception:
        logger.exception("failed to record security event", extra={"event_type": event_type})


async def current_user(
    authorization: Annotated[str | None, Header()] = None,
) -> User:
    try:
        return auth.decode_token(_bearer_token(authorization))
    except ValueError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc


def require_roles(*allowed: Role):
    async def dependency(user: Annotated[User, Depends(current_user)]) -> User:
        if not set(user.roles).intersection(allowed):
            raise HTTPException(status_code=403, detail="insufficient role")
        return user

    return dependency


async def _session_or_404(session_id: UUID) -> TrainingSession:
    session = await store.get(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="session not found")
    return session


@asynccontextmanager
async def _session_operation_lock(session_id: UUID) -> AsyncIterator[None]:
    token = None
    for _ in range(10):
        token = await store.acquire_tick_lock(session_id, 30_000)
        if token is not None:
            break
        await asyncio.sleep(0.01)
    if token is None:
        raise HTTPException(status_code=409, detail="session is busy; retry the operation")
    try:
        yield
    finally:
        await store.release_tick_lock(session_id, token)


def _ensure_session_access(user: User, session: TrainingSession) -> None:
    privileged = {Role.INSTRUCTOR, Role.ADMIN, Role.AUDITOR, Role.METHODOLOGIST}
    if set(user.roles).intersection(privileged):
        return
    if session.trainee_id != user.username:
        raise HTTPException(status_code=403, detail="session belongs to another trainee")


async def _step_session(
    session: TrainingSession, commands: list[OperatorCommand] | None = None
) -> TrainingSession:
    return await runtime.step(session, commands)


async def _finish_session(session: TrainingSession, reason: CompletionReason) -> AssessmentReport:
    return await runtime.finish(session, reason)


@app.get("/healthz")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/readyz")
async def ready() -> dict[str, str]:
    if not await store.healthy():
        raise HTTPException(status_code=503, detail="state store unavailable")
    return {"status": "ready"}


@app.post("/v1/auth/login", response_model=TokenResponse)
async def login(request: LoginRequest, http_request: Request) -> TokenResponse:
    if not isinstance(auth, AuthManager):
        raise HTTPException(status_code=404, detail="local authentication is disabled")
    client_ip = _client_ip(http_request)
    if await store.is_login_locked(request.username):
        await _record_security_event(
            event_type="login",
            subject=request.username,
            subject_ip=client_ip,
            result="failure",
            severity=SecurityEventSeverity.WARNING,
            message="login rejected: account temporarily locked after repeated failed attempts",
        )
        raise HTTPException(status_code=423, detail="account temporarily locked; try again later")
    user = auth.authenticate(request.username, request.password)
    if not user:
        await store.register_failed_login(
            request.username, settings.login_max_attempts, settings.login_lockout_s
        )
        await _record_security_event(
            event_type="login",
            subject=request.username,
            subject_ip=client_ip,
            result="failure",
            severity=SecurityEventSeverity.WARNING,
            message="invalid credentials",
        )
        raise HTTPException(status_code=401, detail="invalid credentials")
    await store.clear_failed_logins(request.username)
    await _record_security_event(
        event_type="login",
        subject=user.username,
        subject_ip=client_ip,
        result="success",
        message="user authenticated",
    )
    return TokenResponse(
        access_token=auth.issue_token(user), must_change_password=user.must_change_password
    )


@app.get("/v1/me", response_model=User)
async def me(user: Annotated[User, Depends(current_user)]) -> User:
    return user


@app.post("/v1/auth/change-password", response_model=TokenResponse)
async def change_password(
    request: ChangePasswordRequest,
    http_request: Request,
    user: Annotated[User, Depends(current_user)],
) -> TokenResponse:
    if not isinstance(auth, AuthManager):
        raise HTTPException(status_code=404, detail="local authentication is disabled")
    try:
        updated = auth.change_password(
            user.username, request.current_password, request.new_password
        )
    except ValueError as exc:
        await _record_security_event(
            event_type="password_change",
            subject=user.username,
            subject_ip=_client_ip(http_request),
            result="failure",
            severity=SecurityEventSeverity.WARNING,
            message=str(exc),
        )
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await store.update_password(user.username, hash_password(request.new_password), False)
    await _record_security_event(
        event_type="password_change",
        subject=user.username,
        subject_ip=_client_ip(http_request),
        result="success",
        message="user changed their own password",
    )
    return TokenResponse(access_token=auth.issue_token(updated), must_change_password=False)


@app.get("/v1/security-events", response_model=list[SecurityEvent])
async def security_events(
    _: Annotated[User, Depends(require_roles(Role.ADMIN, Role.AUDITOR))],
    limit: int = 200,
) -> list[SecurityEvent]:
    return await store.list_security_events(min(max(limit, 1), 1000))


def _public_user(account: StoredUserAccount) -> UserAccount:
    return UserAccount(**account.model_dump(exclude={"password_hash"}))


async def _sync_keycloak_directory() -> list[StoredUserAccount]:
    if keycloak_admin is None:
        raise HTTPException(
            status_code=503,
            detail="Keycloak user provisioning service account is not configured",
        )
    try:
        accounts = await keycloak_admin.list_users()
        await store.sync_users("keycloak", accounts)
        return accounts
    except KeycloakAdminError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/v1/users", response_model=list[UserAccount])
async def users(user: Annotated[User, Depends(current_user)]) -> list[UserAccount]:
    privileged = {Role.INSTRUCTOR, Role.ADMIN, Role.AUDITOR, Role.METHODOLOGIST}
    is_privileged = bool(set(user.roles).intersection(privileged))
    external_auth = not isinstance(auth, AuthManager)
    if external_auth and is_privileged and keycloak_admin is not None:
        accounts = await _sync_keycloak_directory()
    else:
        accounts = await store.list_users()

    if external_auth and not any(account.username == user.username for account in accounts):
        accounts.append(
            StoredUserAccount(
                username=user.username,
                full_name=user.full_name or user.username,
                roles=user.roles,
                identity_provider="keycloak",
                password_hash="",
            )
        )
    if not is_privileged:
        accounts = [account for account in accounts if account.username == user.username]
    return [_public_user(account) for account in accounts]


@app.post("/v1/users/sync", response_model=list[UserAccount])
async def sync_users(
    http_request: Request,
    admin: Annotated[User, Depends(require_roles(Role.ADMIN))],
) -> list[UserAccount]:
    await _record_security_event(
        event_type="user_directory_sync",
        subject=admin.username,
        subject_ip=_client_ip(http_request),
        result="success",
        message="administrator refreshed the personnel directory",
    )
    if isinstance(auth, AuthManager):
        return [_public_user(account) for account in await store.list_users()]
    return [_public_user(account) for account in await _sync_keycloak_directory()]


@app.post("/v1/users", response_model=UserAccount, status_code=201)
async def create_user(
    request: CreateUserRequest,
    http_request: Request,
    admin: Annotated[User, Depends(require_roles(Role.ADMIN))],
) -> UserAccount:
    if isinstance(auth, AuthManager):
        account = StoredUserAccount(
            username=request.username,
            full_name=request.full_name,
            password_hash=hash_password(request.password),
            roles=request.roles,
            must_change_password=True,
        )
        if not await store.create_user(account):
            raise HTTPException(status_code=409, detail="username already exists")
        auth.upsert_record(
            UserRecord(
                username=account.username,
                full_name=account.full_name,
                password_hash=account.password_hash,
                roles=account.roles,
                active=account.active,
                must_change_password=account.must_change_password,
            )
        )
        await _record_security_event(
            event_type="user_created",
            subject=admin.username,
            subject_ip=_client_ip(http_request),
            object_=account.username,
            result="success",
            changed_params={"roles": [role.value for role in account.roles]},
            message="administrator created a local user account",
        )
        return _public_user(account)

    if keycloak_admin is None:
        raise HTTPException(
            status_code=503,
            detail="Keycloak user provisioning service account is not configured",
        )
    try:
        account = await keycloak_admin.create_user(request)
    except KeycloakConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except KeycloakAdminError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    try:
        await store.upsert_user(account)
    except Exception as exc:
        await keycloak_admin.delete_user(account.external_id or "", ignore_errors=True)
        raise HTTPException(
            status_code=503,
            detail="Keycloak user was rolled back because the local directory update failed",
        ) from exc
    await _record_security_event(
        event_type="user_created",
        subject=admin.username,
        subject_ip=_client_ip(http_request),
        object_=account.username,
        result="success",
        changed_params={"roles": [role.value for role in account.roles]},
        message="administrator provisioned a Keycloak user account",
    )
    return _public_user(account)


@app.get("/v1/scenarios")
async def scenarios(_: Annotated[User, Depends(current_user)]):
    return list(all_scenarios())


@app.get("/v1/sessions", response_model=list[TrainingSession])
async def sessions(user: Annotated[User, Depends(current_user)]):
    all_sessions = await store.list()
    if set(user.roles).intersection(
        {Role.INSTRUCTOR, Role.ADMIN, Role.AUDITOR, Role.METHODOLOGIST}
    ):
        return all_sessions
    return [session for session in all_sessions if session.trainee_id == user.username]


@app.post("/v1/sessions", response_model=TrainingSession, status_code=201)
async def create_session(
    request: CreateSessionRequest,
    user: Annotated[User, Depends(require_roles(Role.INSTRUCTOR, Role.ADMIN))],
) -> TrainingSession:
    if request.mode != TrainingMode.COMBAT:
        raise HTTPException(
            status_code=422,
            detail="guided training is started by the operator",
        )
    try:
        scenario = scenario_by_id(request.scenario_id)
    except KeyError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    trainee = await store.get_user(request.trainee_id)
    if (
        trainee is None
        or not trainee.active
        or not set(trainee.roles).intersection({Role.OPERATOR, Role.FIELD_OPERATOR})
    ):
        raise HTTPException(status_code=422, detail="trainee is not an active operator")
    state = _state_for_scenario(scenario, request.feedstock)
    session = TrainingSession(
        scenario_id=scenario.id,
        trainee_id=request.trainee_id,
        instructor_id=user.username,
        mode=request.mode,
        state=state,
        scenario_snapshot=scenario,
        telemetry=[telemetry_point(state)],
    )
    await store.save(session)
    return session


@app.post("/v1/sessions/self", response_model=TrainingSession, status_code=201)
async def start_self_training(
    request: SelfTrainingRequest,
    user: Annotated[
        User,
        Depends(require_roles(Role.OPERATOR, Role.FIELD_OPERATOR)),
    ],
) -> TrainingSession:
    try:
        scenario = scenario_by_id(request.scenario_id)
    except KeyError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    state = _state_for_scenario(scenario, request.feedstock)
    session = TrainingSession(
        scenario_id=scenario.id,
        trainee_id=user.username,
        instructor_id=user.username,
        mode=TrainingMode.TRAINING,
        status=SessionStatus.RUNNING,
        state=state,
        scenario_snapshot=scenario,
        telemetry=[telemetry_point(state)],
    )
    await store.save(session)
    await store.publish(session)
    return session


@app.delete("/v1/sessions")
async def delete_completed_sessions(
    _: Annotated[User, Depends(require_roles(Role.INSTRUCTOR, Role.ADMIN))],
) -> dict[str, int]:
    completed = [
        session for session in await store.list() if session.status == SessionStatus.COMPLETED
    ]
    deleted = 0
    for session in completed:
        async with _session_operation_lock(session.id):
            deleted += await store.delete(session.id)
    return {"deleted": deleted}


@app.get("/v1/sessions/{session_id}", response_model=TrainingSession)
async def get_session(
    session_id: UUID, user: Annotated[User, Depends(current_user)]
) -> TrainingSession:
    session = await _session_or_404(session_id)
    _ensure_session_access(user, session)
    return session


@app.delete("/v1/sessions/{session_id}", status_code=204)
async def delete_session(
    session_id: UUID,
    _: Annotated[User, Depends(require_roles(Role.INSTRUCTOR, Role.ADMIN))],
) -> Response:
    async with _session_operation_lock(session_id):
        await _session_or_404(session_id)
        await store.delete(session_id)
    return Response(status_code=204)


@app.post("/v1/sessions/{session_id}/control", response_model=TrainingSession)
async def control_session(
    session_id: UUID,
    request: ControlRequest,
    _: Annotated[User, Depends(require_roles(Role.INSTRUCTOR, Role.ADMIN))],
) -> TrainingSession:
    async with _session_operation_lock(session_id):
        session = await _session_or_404(session_id)
        session.status = request.status
        await store.save(session)
        await store.publish(session)
        return session


@app.post("/v1/sessions/{session_id}/commands", response_model=TrainingSession)
async def command_session(
    session_id: UUID,
    command: OperatorCommand,
    user: Annotated[
        User,
        Depends(
            require_roles(
                Role.OPERATOR,
                Role.FIELD_OPERATOR,
                Role.INSTRUCTOR,
                Role.ADMIN,
            )
        ),
    ],
) -> TrainingSession:
    async with _session_operation_lock(session_id):
        session = await _session_or_404(session_id)
        _ensure_session_access(user, session)
        if session.status != SessionStatus.RUNNING:
            raise HTTPException(status_code=409, detail="session is not running")
        command.actor_id = user.username
        command.actor_role = user.roles[0]
        event = SessionEvent(
            at_s=session.state.elapsed_s,
            action=command.action,
            value=command.value,
            actor_id=command.actor_id,
            actor_role=command.actor_role,
        )
        session.events.append(event)
        append_event = getattr(store, "append_event", None)
        if append_event:
            await append_event(session.id, event)
        return await _step_session(session, [command])


@app.post("/v1/sessions/{session_id}/complete", response_model=AssessmentReport)
async def complete_session(
    session_id: UUID,
    _: Annotated[User, Depends(require_roles(Role.INSTRUCTOR, Role.ADMIN))],
) -> AssessmentReport:
    async with _session_operation_lock(session_id):
        session = await _session_or_404(session_id)
        return await _finish_session(session, CompletionReason.INSTRUCTOR)


@app.post(
    "/v1/sessions/{session_id}/ai/explanation",
    response_model=AIExplanation,
)
async def explain_session_errors(
    session_id: UUID,
    user: Annotated[User, Depends(current_user)],
) -> AIExplanation:
    session = await _session_or_404(session_id)
    _ensure_session_access(user, session)
    report = session.assessment_report
    if report is None:
        raise HTTPException(status_code=409, detail="session assessment is not available")
    if not report.detected_errors:
        raise HTTPException(status_code=409, detail="session has no detected errors")
    scenario = scenario_by_id(session.scenario_id)
    request = ExplainOperatorErrorRequest(
        session_id=session.id,
        scenario_id=scenario.id,
        scenario_title=scenario.title,
        scenario_source_ref=scenario.source_ref,
        assessor_version=report.assessor_version,
        errors=report.detected_errors,
        assessor_feedback=report.feedback,
        timeline=[
            AIEventEvidence(at_s=event.at_s, action=event.action, value=event.value)
            for event in session.events
        ],
        expected_actions=[
            AIExpectedActionEvidence(
                action=expected.action,
                rationale=expected.rationale,
                max_delay_s=expected.max_delay_s,
            )
            for expected in scenario.expected_actions
        ],
        performance_metrics=report.performance_metrics,
    )
    explanation = await ai_client.explain_operator_error(request)
    await store.append_ai_interaction(request, explanation)
    return explanation


@app.post(
    "/v1/sessions/{session_id}/ai/question",
    response_model=TrainingAnswer,
)
async def ask_virtual_instructor(
    session_id: UUID,
    payload: TrainingQuestionInput,
    user: Annotated[User, Depends(current_user)],
) -> TrainingAnswer:
    session = await _session_or_404(session_id)
    _ensure_session_access(user, session)
    scenario = session.scenario_snapshot or scenario_by_id(session.scenario_id)
    knowledge = retrieve_knowledge(
        payload.question,
        all_scenarios(),
        scenario_id=scenario.id,
        documents=await store.list_knowledge_documents(),
    )
    request = TrainingQuestionRequest(
        question=payload.question,
        session_id=session.id,
        scenario_id=scenario.id,
        current_state=session.state,
        timeline=[
            AIEventEvidence(at_s=event.at_s, action=event.action, value=event.value)
            for event in session.events[-100:]
        ],
        knowledge=knowledge,
        forecast_context=[
            item.model_dump(mode="json")
            for item in early_warning(
                session.id,
                session.telemetry,
                session.state,
            ).warnings
        ],
        optimization_context=optimize_operating_mode(session.state).model_dump(mode="json"),
    )
    answer = await ai_client.answer_training_question(request)
    await store.append_ai_interaction(request, answer)
    return answer


@app.post("/v1/knowledge-documents", response_model=KnowledgeDocument, status_code=201)
async def create_knowledge_document(
    payload: KnowledgeDocumentRequest,
    user: Annotated[User, Depends(require_roles(Role.METHODOLOGIST, Role.ADMIN))],
) -> KnowledgeDocument:
    document = KnowledgeDocument(**payload.model_dump(), created_by=user.username)
    await store.save_knowledge_document(document)
    return document


@app.get("/v1/knowledge-documents", response_model=list[KnowledgeDocument])
async def knowledge_documents(
    _: Annotated[
        User,
        Depends(require_roles(Role.METHODOLOGIST, Role.ADMIN, Role.INSTRUCTOR)),
    ],
) -> list[KnowledgeDocument]:
    return await store.list_knowledge_documents()


@app.post(
    "/v1/knowledge-documents/{document_id}/approve",
    response_model=KnowledgeDocument,
)
async def approve_knowledge_document(
    document_id: UUID,
    user: Annotated[User, Depends(require_roles(Role.METHODOLOGIST, Role.ADMIN))],
) -> KnowledgeDocument:
    document = await store.get_knowledge_document(document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="knowledge document not found")
    if document.created_by == user.username:
        raise HTTPException(status_code=409, detail="author cannot approve own knowledge document")
    document.approved = True
    document.approved_by = user.username
    await store.save_knowledge_document(document)
    return document


@app.get(
    "/v1/trainees/{trainee_id}/learning-profile",
    response_model=LearningProfile,
)
async def learning_profile(
    trainee_id: str,
    user: Annotated[User, Depends(current_user)],
) -> LearningProfile:
    privileged = {Role.INSTRUCTOR, Role.ADMIN, Role.AUDITOR, Role.METHODOLOGIST}
    if trainee_id != user.username and not set(user.roles).intersection(privileged):
        raise HTTPException(status_code=403, detail="learning profile belongs to another trainee")
    return build_learning_profile(trainee_id, await store.list(), all_scenarios())


@app.get(
    "/v1/sessions/{session_id}/optimization",
    response_model=OperatingRecommendation,
)
async def session_optimization(
    session_id: UUID,
    user: Annotated[User, Depends(current_user)],
) -> OperatingRecommendation:
    session = await _session_or_404(session_id)
    _ensure_session_access(user, session)
    return optimize_operating_mode(session.state)


@app.get(
    "/v1/sessions/{session_id}/early-warning",
    response_model=EarlyWarningReport,
)
async def session_early_warning(
    session_id: UUID,
    user: Annotated[User, Depends(current_user)],
    horizon_s: float = 240.0,
) -> EarlyWarningReport:
    session = await _session_or_404(session_id)
    _ensure_session_access(user, session)
    if not 30 <= horizon_s <= 1800:
        raise HTTPException(status_code=422, detail="horizon_s must be between 30 and 1800")
    return early_warning(session.id, session.telemetry, session.state, horizon_s)


@app.post("/v1/scenario-drafts", response_model=ScenarioDraft, status_code=201)
async def create_scenario_draft(
    payload: ScenarioDraftRequest,
    user: Annotated[User, Depends(require_roles(Role.METHODOLOGIST, Role.ADMIN))],
) -> ScenarioDraft:
    ai_request = ScenarioDraftAIRequest(
        **payload.model_dump(),
        allowed_actions=sorted(SUPPORTED_ACTIONS),
        allowed_disturbances=sorted(SUPPORTED_DISTURBANCES),
    )
    response = await ai_client.draft_scenario(ai_request)
    await store.append_ai_interaction(ai_request, response)
    validation_errors: list[str] = []
    if any(item.action not in SUPPORTED_ACTIONS for item in response.content.expected_actions):
        validation_errors.append("Черновик содержит неподдерживаемые действия")
    if any(item.type not in SUPPORTED_DISTURBANCES for item in response.content.disturbances):
        validation_errors.append("Черновик содержит неподдерживаемые возмущения")
    draft = ScenarioDraft(
        created_by=user.username,
        request=payload,
        content=response.content,
        provider=response.provider,
        model_alias=response.model_alias,
        policy_version=response.policy_version,
        approvals=[user.username],
        validation_errors=validation_errors,
    )
    await store.save_scenario_draft(draft)
    return draft


@app.get("/v1/scenario-drafts", response_model=list[ScenarioDraft])
async def scenario_drafts(
    _: Annotated[
        User,
        Depends(require_roles(Role.METHODOLOGIST, Role.ADMIN, Role.INSTRUCTOR)),
    ],
) -> list[ScenarioDraft]:
    return await store.list_scenario_drafts()


@app.post("/v1/scenario-drafts/{draft_id}/review", response_model=ScenarioDraft)
async def review_scenario_draft(
    draft_id: UUID,
    payload: ScenarioDraftApproval,
    user: Annotated[User, Depends(require_roles(Role.METHODOLOGIST, Role.ADMIN))],
) -> ScenarioDraft:
    draft = await store.get_scenario_draft(draft_id)
    if draft is None:
        raise HTTPException(status_code=404, detail="scenario draft not found")
    if draft.status in {ScenarioDraftStatus.APPROVED, ScenarioDraftStatus.REJECTED}:
        raise HTTPException(status_code=409, detail="scenario draft review is complete")
    if not payload.approve:
        draft.status = ScenarioDraftStatus.REJECTED
        await store.save_scenario_draft(draft)
        return draft
    if draft.created_by == user.username:
        raise HTTPException(status_code=409, detail="author cannot approve own scenario draft")
    if user.username not in draft.approvals:
        draft.approvals.append(user.username)
    if len(draft.approvals) >= 2:
        if draft.validation_errors:
            raise HTTPException(status_code=409, detail="scenario draft failed validation")
        scenario_id = f"GEN-{str(draft.id).split('-')[0].upper()}"
        published = Scenario(
            id=scenario_id,
            title=draft.content.title,
            kind=draft.content.kind,
            description=draft.content.description,
            disturbances=draft.content.disturbances,
            expected_actions=draft.content.expected_actions,
            forbidden_actions=draft.content.forbidden_actions,
            success_conditions=draft.content.success_conditions,
            source_ref="; ".join(draft.request.source_refs),
            tags=["AI-draft-approved", *draft.content.tags],
        )
        state = initial_state(published)
        for _ in range(4):
            state = simulate_step(
                SimulationStepRequest(scenario=published, state=state, dt_s=0.5)
            ).state
        draft.published_scenario = published
        draft.status = ScenarioDraftStatus.APPROVED
        register_scenario(published)
    await store.save_scenario_draft(draft)
    return draft


@app.websocket("/v1/ws/sessions/{session_id}")
async def session_socket(
    websocket: WebSocket,
    session_id: UUID,
) -> None:
    protocols = [
        value.strip()
        for value in websocket.headers.get("sec-websocket-protocol", "").split(",")
        if value.strip()
    ]
    try:
        if len(protocols) != 2 or protocols[0] != "oilcode":
            raise ValueError("missing websocket protocol")
        user = auth.decode_token(protocols[1])
    except ValueError:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return
    session = await store.get(session_id)
    if not session:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return
    try:
        _ensure_session_access(user, session)
    except HTTPException:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return
    await websocket.accept(subprotocol="oilcode")

    async def sender() -> None:
        session = await store.get(session_id)
        if session:
            await websocket.send_text(session.model_dump_json())
        async for payload in store.subscribe(session_id):
            await websocket.send_text(payload)

    sender_task = asyncio.create_task(sender())
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        sender_task.cancel()
