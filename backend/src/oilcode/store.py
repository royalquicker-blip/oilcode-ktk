from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import UUID, uuid4

from oilcode.domain import (
    KnowledgeDocument,
    ScenarioDraft,
    SecurityEvent,
    SessionEvent,
    SessionStatus,
    StoredUserAccount,
    TrainingSession,
)


class SessionStore(Protocol):
    async def start(self) -> None: ...
    async def close(self) -> None: ...
    async def healthy(self) -> bool: ...
    async def save(self, session: TrainingSession) -> None: ...
    async def get(self, session_id: UUID) -> TrainingSession | None: ...
    async def list(self) -> list[TrainingSession]: ...
    async def list_running(self) -> list[TrainingSession]: ...
    async def delete(self, session_id: UUID) -> bool: ...
    async def acquire_tick_lock(self, session_id: UUID, ttl_ms: int) -> str | None: ...
    async def release_tick_lock(self, session_id: UUID, token: str) -> None: ...
    async def publish(self, session: TrainingSession) -> None: ...
    async def append_ai_interaction(
        self,
        request: Any,
        response: Any,
    ) -> None: ...
    async def upsert_user(self, user: StoredUserAccount) -> None: ...
    async def create_user(self, user: StoredUserAccount) -> bool: ...
    async def get_user(self, username: str) -> StoredUserAccount | None: ...
    async def list_users(self) -> list[StoredUserAccount]: ...
    async def sync_users(self, identity_provider: str, users: list[StoredUserAccount]) -> None: ...
    async def save_scenario_draft(self, draft: ScenarioDraft) -> None: ...
    async def get_scenario_draft(self, draft_id: UUID) -> ScenarioDraft | None: ...
    async def list_scenario_drafts(self) -> list[ScenarioDraft]: ...
    async def save_knowledge_document(self, document: KnowledgeDocument) -> None: ...
    async def get_knowledge_document(self, document_id: UUID) -> KnowledgeDocument | None: ...
    async def list_knowledge_documents(self) -> list[KnowledgeDocument]: ...
    async def update_password(
        self, username: str, password_hash: str, must_change_password: bool
    ) -> None: ...
    async def is_login_locked(self, username: str) -> bool: ...
    async def register_failed_login(
        self, username: str, max_attempts: int, lockout_s: int
    ) -> None: ...
    async def clear_failed_logins(self, username: str) -> None: ...
    async def record_security_event(self, event: SecurityEvent) -> None: ...
    async def list_security_events(self, limit: int = 200) -> list[SecurityEvent]: ...
    def subscribe(self, session_id: UUID) -> AsyncIterator[str]: ...


class MemoryStore:
    def __init__(self) -> None:
        self.sessions: dict[UUID, TrainingSession] = {}
        self.locks: dict[UUID, tuple[str, asyncio.TimerHandle]] = {}
        self.subscribers: dict[UUID, list[asyncio.Queue[str]]] = {}
        self.ai_interactions: list[tuple[Any, Any]] = []
        self.users: dict[str, StoredUserAccount] = {}
        self.scenario_drafts: dict[UUID, ScenarioDraft] = {}
        self.knowledge_documents: dict[UUID, KnowledgeDocument] = {}
        self.login_failures: dict[str, int] = {}
        self.login_locked_until: dict[str, float] = {}
        self.security_events: list[SecurityEvent] = []

    async def start(self) -> None:
        return None

    async def close(self) -> None:
        return None

    async def healthy(self) -> bool:
        return True

    async def save(self, session: TrainingSession) -> None:
        session.updated_at = datetime.now(UTC)
        self.sessions[session.id] = session.model_copy(deep=True)

    async def get(self, session_id: UUID) -> TrainingSession | None:
        session = self.sessions.get(session_id)
        return session.model_copy(deep=True) if session else None

    async def list(self) -> list[TrainingSession]:
        return [item.model_copy(deep=True) for item in self.sessions.values()]

    async def list_running(self) -> list[TrainingSession]:
        return [
            item.model_copy(deep=True)
            for item in self.sessions.values()
            if item.status == SessionStatus.RUNNING
        ]

    async def delete(self, session_id: UUID) -> bool:
        existed = self.sessions.pop(session_id, None) is not None
        lock = self.locks.pop(session_id, None)
        if lock:
            lock[1].cancel()
        self.subscribers.pop(session_id, None)
        return existed

    async def acquire_tick_lock(self, session_id: UUID, ttl_ms: int) -> str | None:
        if session_id in self.locks:
            return None
        token = str(uuid4())
        handle = asyncio.get_running_loop().call_later(
            ttl_ms / 1000, self._expire_tick_lock, session_id, token
        )
        self.locks[session_id] = (token, handle)
        return token

    def _expire_tick_lock(self, session_id: UUID, token: str) -> None:
        current = self.locks.get(session_id)
        if current and current[0] == token:
            self.locks.pop(session_id, None)

    async def release_tick_lock(self, session_id: UUID, token: str) -> None:
        current = self.locks.get(session_id)
        if current and current[0] == token:
            current[1].cancel()
            self.locks.pop(session_id, None)

    async def publish(self, session: TrainingSession) -> None:
        payload = session.model_dump_json()
        for queue in self.subscribers.get(session.id, []):
            await queue.put(payload)

    async def append_ai_interaction(
        self,
        request: Any,
        response: Any,
    ) -> None:
        self.ai_interactions.append((request.model_copy(deep=True), response.model_copy(deep=True)))

    async def upsert_user(self, user: StoredUserAccount) -> None:
        self.users[user.username] = user.model_copy(deep=True)

    async def create_user(self, user: StoredUserAccount) -> bool:
        if user.username in self.users:
            return False
        self.users[user.username] = user.model_copy(deep=True)
        return True

    async def get_user(self, username: str) -> StoredUserAccount | None:
        user = self.users.get(username)
        return user.model_copy(deep=True) if user else None

    async def list_users(self) -> list[StoredUserAccount]:
        return [self.users[key].model_copy(deep=True) for key in sorted(self.users)]

    async def sync_users(self, identity_provider: str, users: list[StoredUserAccount]) -> None:
        usernames = {user.username for user in users}
        for username, current in list(self.users.items()):
            if current.identity_provider == identity_provider and username not in usernames:
                self.users[username] = current.model_copy(update={"active": False}, deep=True)
        for user in users:
            self.users[user.username] = user.model_copy(deep=True)

    async def update_password(
        self, username: str, password_hash: str, must_change_password: bool
    ) -> None:
        current = self.users.get(username)
        if not current:
            return
        self.users[username] = current.model_copy(
            update={"password_hash": password_hash, "must_change_password": must_change_password},
            deep=True,
        )

    async def is_login_locked(self, username: str) -> bool:
        until = self.login_locked_until.get(username)
        if until is None:
            return False
        if until > time.time():
            return True
        self.login_locked_until.pop(username, None)
        self.login_failures.pop(username, None)
        return False

    async def register_failed_login(self, username: str, max_attempts: int, lockout_s: int) -> None:
        count = self.login_failures.get(username, 0) + 1
        if count >= max_attempts:
            self.login_locked_until[username] = time.time() + lockout_s
            self.login_failures.pop(username, None)
        else:
            self.login_failures[username] = count

    async def clear_failed_logins(self, username: str) -> None:
        self.login_failures.pop(username, None)
        self.login_locked_until.pop(username, None)

    async def record_security_event(self, event: SecurityEvent) -> None:
        self.security_events.append(event.model_copy(deep=True))

    async def list_security_events(self, limit: int = 200) -> list[SecurityEvent]:
        return [
            item.model_copy(deep=True)
            for item in sorted(
                self.security_events, key=lambda value: value.occurred_at, reverse=True
            )[:limit]
        ]

    async def save_scenario_draft(self, draft: ScenarioDraft) -> None:
        self.scenario_drafts[draft.id] = draft.model_copy(deep=True)

    async def get_scenario_draft(self, draft_id: UUID) -> ScenarioDraft | None:
        draft = self.scenario_drafts.get(draft_id)
        return draft.model_copy(deep=True) if draft else None

    async def list_scenario_drafts(self) -> list[ScenarioDraft]:
        return [
            item.model_copy(deep=True)
            for item in sorted(
                self.scenario_drafts.values(), key=lambda value: value.created_at, reverse=True
            )
        ]

    async def save_knowledge_document(self, document: KnowledgeDocument) -> None:
        self.knowledge_documents[document.id] = document.model_copy(deep=True)

    async def get_knowledge_document(self, document_id: UUID) -> KnowledgeDocument | None:
        document = self.knowledge_documents.get(document_id)
        return document.model_copy(deep=True) if document else None

    async def list_knowledge_documents(self) -> list[KnowledgeDocument]:
        return [
            item.model_copy(deep=True)
            for item in sorted(
                self.knowledge_documents.values(),
                key=lambda value: value.created_at,
                reverse=True,
            )
        ]

    async def subscribe(self, session_id: UUID) -> AsyncIterator[str]:
        queue: asyncio.Queue[str] = asyncio.Queue(maxsize=10)
        self.subscribers.setdefault(session_id, []).append(queue)
        try:
            while True:
                yield await queue.get()
        finally:
            self.subscribers[session_id].remove(queue)


class RedisStore:
    def __init__(self, redis_url: str, database_url: str) -> None:
        import asyncpg
        from redis.asyncio import Redis

        self._redis_cls = Redis
        self._asyncpg = asyncpg
        self.redis_url = redis_url
        self.database_url = database_url
        self.redis = None
        self.pool = None

    async def start(self) -> None:
        self.redis = self._redis_cls.from_url(self.redis_url, decode_responses=True)
        self.pool = await self._asyncpg.create_pool(self.database_url, min_size=1, max_size=5)
        async with self.pool.acquire() as connection:
            await connection.execute(
                """
                CREATE TABLE IF NOT EXISTS training_sessions (
                    id UUID PRIMARY KEY,
                    scenario_id TEXT NOT NULL,
                    trainee_id TEXT NOT NULL,
                    instructor_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    payload JSONB NOT NULL,
                    created_at TIMESTAMPTZ NOT NULL,
                    updated_at TIMESTAMPTZ NOT NULL
                );
                CREATE TABLE IF NOT EXISTS training_events (
                    id BIGSERIAL PRIMARY KEY,
                    session_id UUID NOT NULL,
                    at_s DOUBLE PRECISION NOT NULL,
                    action TEXT NOT NULL,
                    actor_id TEXT NOT NULL,
                    actor_role TEXT NOT NULL,
                    payload JSONB NOT NULL,
                    created_at TIMESTAMPTZ NOT NULL
                );
                CREATE INDEX IF NOT EXISTS ix_training_events_session
                ON training_events(session_id, at_s);
                CREATE TABLE IF NOT EXISTS ai_interactions (
                    request_id UUID PRIMARY KEY,
                    session_id UUID NOT NULL,
                    task_type TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    model_alias TEXT NOT NULL,
                    policy_version TEXT NOT NULL,
                    request_payload JSONB NOT NULL,
                    response_payload JSONB NOT NULL,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                );
                CREATE INDEX IF NOT EXISTS ix_ai_interactions_session
                ON ai_interactions(session_id, created_at);
                ALTER TABLE ai_interactions
                    ALTER COLUMN session_id DROP NOT NULL;
                CREATE TABLE IF NOT EXISTS app_users (
                    username TEXT PRIMARY KEY,
                    full_name TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    roles JSONB NOT NULL,
                    active BOOLEAN NOT NULL DEFAULT TRUE,
                    identity_provider TEXT NOT NULL DEFAULT 'local',
                    external_id TEXT,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                );
                ALTER TABLE app_users
                    ADD COLUMN IF NOT EXISTS identity_provider TEXT NOT NULL DEFAULT 'local';
                ALTER TABLE app_users
                    ADD COLUMN IF NOT EXISTS external_id TEXT;
                ALTER TABLE app_users
                    ADD COLUMN IF NOT EXISTS must_change_password BOOLEAN NOT NULL DEFAULT FALSE;
                CREATE UNIQUE INDEX IF NOT EXISTS ux_app_users_external_identity
                    ON app_users(identity_provider, external_id)
                    WHERE external_id IS NOT NULL;
                CREATE TABLE IF NOT EXISTS security_events (
                    id UUID PRIMARY KEY,
                    occurred_at TIMESTAMPTZ NOT NULL,
                    vendor TEXT NOT NULL,
                    product TEXT NOT NULL,
                    host TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    subject_ip TEXT,
                    object TEXT,
                    changed_params JSONB NOT NULL,
                    result TEXT NOT NULL,
                    message TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS ix_security_events_occurred_at
                    ON security_events(occurred_at DESC);
                CREATE TABLE IF NOT EXISTS scenario_drafts (
                    id UUID PRIMARY KEY,
                    status TEXT NOT NULL,
                    created_by TEXT NOT NULL,
                    payload JSONB NOT NULL,
                    created_at TIMESTAMPTZ NOT NULL,
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                );
                CREATE INDEX IF NOT EXISTS ix_scenario_drafts_status
                    ON scenario_drafts(status, updated_at DESC);
                CREATE TABLE IF NOT EXISTS knowledge_documents (
                    id UUID PRIMARY KEY,
                    source_id TEXT NOT NULL UNIQUE,
                    approved BOOLEAN NOT NULL,
                    payload JSONB NOT NULL,
                    created_at TIMESTAMPTZ NOT NULL,
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                );
                """
            )

    async def close(self) -> None:
        if self.redis:
            await self.redis.aclose()
        if self.pool:
            await self.pool.close()

    async def healthy(self) -> bool:
        if not self.redis or not self.pool:
            return False
        try:
            return bool(await self.redis.ping() and await self.pool.fetchval("SELECT 1"))
        except Exception:
            return False

    async def save(self, session: TrainingSession) -> None:
        if not self.redis or not self.pool:
            raise RuntimeError("store not started")
        session.updated_at = datetime.now(UTC)
        payload = session.model_dump_json()
        await self.redis.set(f"session:{session.id}", payload, ex=86400)
        async with self.pool.acquire() as connection:
            await connection.execute(
                """
                INSERT INTO training_sessions
                    (id, scenario_id, trainee_id, instructor_id, status, payload,
                     created_at, updated_at)
                VALUES ($1,$2,$3,$4,$5,$6::jsonb,$7,$8)
                ON CONFLICT (id) DO UPDATE SET
                    status=EXCLUDED.status, payload=EXCLUDED.payload,
                    updated_at=EXCLUDED.updated_at
                """,
                session.id,
                session.scenario_id,
                session.trainee_id,
                session.instructor_id,
                session.status.value,
                payload,
                session.created_at,
                session.updated_at,
            )

    async def append_event(self, session_id: UUID, event: SessionEvent) -> None:
        if not self.pool:
            return
        async with self.pool.acquire() as connection:
            await connection.execute(
                """
                INSERT INTO training_events
                    (session_id, at_s, action, actor_id, actor_role, payload, created_at)
                VALUES ($1,$2,$3,$4,$5,$6::jsonb,$7)
                """,
                session_id,
                event.at_s,
                event.action,
                event.actor_id,
                event.actor_role.value,
                event.model_dump_json(),
                event.created_at,
            )

    async def get(self, session_id: UUID) -> TrainingSession | None:
        if not self.redis or not self.pool:
            raise RuntimeError("store not started")
        payload = await self.redis.get(f"session:{session_id}")
        if payload:
            return TrainingSession.model_validate_json(payload)
        payload = await self.pool.fetchval(
            "SELECT payload::text FROM training_sessions WHERE id=$1", session_id
        )
        return TrainingSession.model_validate_json(payload) if payload else None

    async def list(self) -> list[TrainingSession]:
        if not self.pool:
            raise RuntimeError("store not started")
        rows = await self.pool.fetch(
            "SELECT payload::text FROM training_sessions ORDER BY updated_at DESC LIMIT 200"
        )
        return [TrainingSession.model_validate_json(row[0]) for row in rows]

    async def list_running(self) -> list[TrainingSession]:
        if not self.pool:
            raise RuntimeError("store not started")
        rows = await self.pool.fetch(
            "SELECT payload::text FROM training_sessions WHERE status=$1",
            SessionStatus.RUNNING.value,
        )
        return [TrainingSession.model_validate_json(row[0]) for row in rows]

    async def delete(self, session_id: UUID) -> bool:
        if not self.redis or not self.pool:
            raise RuntimeError("store not started")
        async with self.pool.acquire() as connection, connection.transaction():
            await connection.execute("DELETE FROM training_events WHERE session_id=$1", session_id)
            result = await connection.execute(
                "DELETE FROM training_sessions WHERE id=$1", session_id
            )
        await self.redis.delete(f"session:{session_id}", f"tick-lock:{session_id}")
        return result == "DELETE 1"

    async def acquire_tick_lock(self, session_id: UUID, ttl_ms: int) -> str | None:
        if not self.redis:
            return None
        token = str(uuid4())
        acquired = await self.redis.set(f"tick-lock:{session_id}", token, px=ttl_ms, nx=True)
        return token if acquired else None

    async def release_tick_lock(self, session_id: UUID, token: str) -> None:
        if not self.redis:
            return
        await self.redis.eval(
            """
            if redis.call('get', KEYS[1]) == ARGV[1] then
                return redis.call('del', KEYS[1])
            end
            return 0
            """,
            1,
            f"tick-lock:{session_id}",
            token,
        )

    async def publish(self, session: TrainingSession) -> None:
        if self.redis:
            await self.redis.publish(f"session-updates:{session.id}", session.model_dump_json())

    async def append_ai_interaction(
        self,
        request: Any,
        response: Any,
    ) -> None:
        if not self.pool:
            raise RuntimeError("store not started")
        async with self.pool.acquire() as connection:
            await connection.execute(
                """
                INSERT INTO ai_interactions
                    (request_id, session_id, task_type, provider, model_alias,
                     policy_version, request_payload, response_payload)
                VALUES ($1,$2,$3,$4,$5,$6,$7::jsonb,$8::jsonb)
                ON CONFLICT (request_id) DO NOTHING
                """,
                request.request_id,
                getattr(request, "session_id", None),
                request.task_type,
                response.provider,
                response.model_alias,
                response.policy_version,
                request.model_dump_json(),
                response.model_dump_json(),
            )

    async def save_scenario_draft(self, draft: ScenarioDraft) -> None:
        if not self.pool:
            raise RuntimeError("store not started")
        async with self.pool.acquire() as connection:
            await connection.execute(
                """
                INSERT INTO scenario_drafts (id, status, created_by, payload, created_at)
                VALUES ($1,$2,$3,$4::jsonb,$5)
                ON CONFLICT (id) DO UPDATE SET
                    status=EXCLUDED.status,
                    payload=EXCLUDED.payload,
                    updated_at=NOW()
                """,
                draft.id,
                draft.status.value,
                draft.created_by,
                draft.model_dump_json(),
                draft.created_at,
            )

    async def get_scenario_draft(self, draft_id: UUID) -> ScenarioDraft | None:
        if not self.pool:
            raise RuntimeError("store not started")
        payload = await self.pool.fetchval(
            "SELECT payload::text FROM scenario_drafts WHERE id=$1", draft_id
        )
        return ScenarioDraft.model_validate_json(payload) if payload else None

    async def list_scenario_drafts(self) -> list[ScenarioDraft]:
        if not self.pool:
            raise RuntimeError("store not started")
        rows = await self.pool.fetch(
            "SELECT payload::text FROM scenario_drafts ORDER BY updated_at DESC LIMIT 200"
        )
        return [ScenarioDraft.model_validate_json(row[0]) for row in rows]

    async def save_knowledge_document(self, document: KnowledgeDocument) -> None:
        if not self.pool:
            raise RuntimeError("store not started")
        async with self.pool.acquire() as connection:
            await connection.execute(
                """
                INSERT INTO knowledge_documents (id, source_id, approved, payload, created_at)
                VALUES ($1,$2,$3,$4::jsonb,$5)
                ON CONFLICT (source_id) DO UPDATE SET
                    id=EXCLUDED.id,
                    approved=EXCLUDED.approved,
                    payload=EXCLUDED.payload,
                    updated_at=NOW()
                """,
                document.id,
                document.source_id,
                document.approved,
                document.model_dump_json(),
                document.created_at,
            )

    async def get_knowledge_document(self, document_id: UUID) -> KnowledgeDocument | None:
        if not self.pool:
            raise RuntimeError("store not started")
        payload = await self.pool.fetchval(
            "SELECT payload::text FROM knowledge_documents WHERE id=$1", document_id
        )
        return KnowledgeDocument.model_validate_json(payload) if payload else None

    async def list_knowledge_documents(self) -> list[KnowledgeDocument]:
        if not self.pool:
            raise RuntimeError("store not started")
        rows = await self.pool.fetch(
            "SELECT payload::text FROM knowledge_documents ORDER BY updated_at DESC LIMIT 1000"
        )
        return [KnowledgeDocument.model_validate_json(row[0]) for row in rows]

    async def upsert_user(self, user: StoredUserAccount) -> None:
        if not self.pool:
            raise RuntimeError("store not started")
        async with self.pool.acquire() as connection:
            await connection.execute(
                """
                INSERT INTO app_users
                    (username, full_name, password_hash, roles, active,
                     identity_provider, external_id, created_at, must_change_password)
                VALUES ($1,$2,$3,$4::jsonb,$5,$6,$7,$8,$9)
                ON CONFLICT (username) DO UPDATE SET
                    full_name=EXCLUDED.full_name,
                    password_hash=EXCLUDED.password_hash,
                    roles=EXCLUDED.roles,
                    active=EXCLUDED.active,
                    identity_provider=EXCLUDED.identity_provider,
                    external_id=EXCLUDED.external_id,
                    must_change_password=EXCLUDED.must_change_password
                """,
                user.username,
                user.full_name,
                user.password_hash,
                json.dumps([role.value for role in user.roles]),
                user.active,
                user.identity_provider,
                user.external_id,
                user.created_at,
                user.must_change_password,
            )

    async def create_user(self, user: StoredUserAccount) -> bool:
        if not self.pool:
            raise RuntimeError("store not started")
        async with self.pool.acquire() as connection:
            result = await connection.execute(
                """
                INSERT INTO app_users
                    (username, full_name, password_hash, roles, active,
                     identity_provider, external_id, created_at, must_change_password)
                VALUES ($1,$2,$3,$4::jsonb,$5,$6,$7,$8,$9)
                ON CONFLICT (username) DO NOTHING
                """,
                user.username,
                user.full_name,
                user.password_hash,
                json.dumps([role.value for role in user.roles]),
                user.active,
                user.identity_provider,
                user.external_id,
                user.created_at,
                user.must_change_password,
            )
        return result == "INSERT 0 1"

    async def get_user(self, username: str) -> StoredUserAccount | None:
        if not self.pool:
            raise RuntimeError("store not started")
        row = await self.pool.fetchrow(
            """
            SELECT username, full_name, password_hash, roles::text, active,
                   identity_provider, external_id, created_at, must_change_password
            FROM app_users WHERE username=$1
            """,
            username,
        )
        return self._stored_user(row) if row else None

    async def list_users(self) -> list[StoredUserAccount]:
        if not self.pool:
            raise RuntimeError("store not started")
        rows = await self.pool.fetch(
            """
            SELECT username, full_name, password_hash, roles::text, active,
                   identity_provider, external_id, created_at, must_change_password
            FROM app_users ORDER BY full_name, username
            """
        )
        return [self._stored_user(row) for row in rows]

    async def sync_users(self, identity_provider: str, users: list[StoredUserAccount]) -> None:
        if not self.pool:
            raise RuntimeError("store not started")
        usernames = [user.username for user in users]
        async with self.pool.acquire() as connection, connection.transaction():
            await connection.execute(
                """
                UPDATE app_users SET active=FALSE
                WHERE identity_provider=$1 AND NOT (username = ANY($2::text[]))
                """,
                identity_provider,
                usernames,
            )
            for user in users:
                await connection.execute(
                    """
                    INSERT INTO app_users
                        (username, full_name, password_hash, roles, active,
                         identity_provider, external_id, created_at, must_change_password)
                    VALUES ($1,$2,$3,$4::jsonb,$5,$6,$7,$8,$9)
                    ON CONFLICT (username) DO UPDATE SET
                        full_name=EXCLUDED.full_name,
                        password_hash=EXCLUDED.password_hash,
                        roles=EXCLUDED.roles,
                        active=EXCLUDED.active,
                        identity_provider=EXCLUDED.identity_provider,
                        external_id=EXCLUDED.external_id,
                        must_change_password=EXCLUDED.must_change_password
                    """,
                    user.username,
                    user.full_name,
                    user.password_hash,
                    json.dumps([role.value for role in user.roles]),
                    user.active,
                    user.identity_provider,
                    user.external_id,
                    user.created_at,
                    user.must_change_password,
                )

    async def update_password(
        self, username: str, password_hash: str, must_change_password: bool
    ) -> None:
        if not self.pool:
            raise RuntimeError("store not started")
        async with self.pool.acquire() as connection:
            await connection.execute(
                """
                UPDATE app_users SET password_hash=$2, must_change_password=$3
                WHERE username=$1
                """,
                username,
                password_hash,
                must_change_password,
            )

    async def is_login_locked(self, username: str) -> bool:
        if not self.redis:
            return False
        return bool(await self.redis.exists(f"login-lock:{username}"))

    async def register_failed_login(self, username: str, max_attempts: int, lockout_s: int) -> None:
        if not self.redis:
            return
        key = f"login-fail:{username}"
        count = await self.redis.incr(key)
        if count == 1:
            await self.redis.expire(key, lockout_s)
        if count >= max_attempts:
            await self.redis.set(f"login-lock:{username}", "1", ex=lockout_s)
            await self.redis.delete(key)

    async def clear_failed_logins(self, username: str) -> None:
        if not self.redis:
            return
        await self.redis.delete(f"login-fail:{username}", f"login-lock:{username}")

    async def record_security_event(self, event: SecurityEvent) -> None:
        if not self.pool:
            raise RuntimeError("store not started")
        async with self.pool.acquire() as connection:
            await connection.execute(
                """
                INSERT INTO security_events
                    (id, occurred_at, vendor, product, host, event_type, severity,
                     subject, subject_ip, object, changed_params, result, message)
                VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11::jsonb,$12,$13)
                """,
                event.id,
                event.occurred_at,
                event.vendor,
                event.product,
                event.host,
                event.event_type,
                event.severity.value,
                event.subject,
                event.subject_ip,
                event.object,
                json.dumps(event.changed_params),
                event.result,
                event.message,
            )

    async def list_security_events(self, limit: int = 200) -> list[SecurityEvent]:
        if not self.pool:
            raise RuntimeError("store not started")
        rows = await self.pool.fetch(
            """
            SELECT id, occurred_at, vendor, product, host, event_type, severity,
                   subject, subject_ip, object, changed_params::text, result, message
            FROM security_events ORDER BY occurred_at DESC LIMIT $1
            """,
            limit,
        )
        return [
            SecurityEvent(
                id=row["id"],
                occurred_at=row["occurred_at"],
                vendor=row["vendor"],
                product=row["product"],
                host=row["host"],
                event_type=row["event_type"],
                severity=row["severity"],
                subject=row["subject"],
                subject_ip=row["subject_ip"],
                object=row["object"],
                changed_params=json.loads(row["changed_params"]),
                result=row["result"],
                message=row["message"],
            )
            for row in rows
        ]

    @staticmethod
    def _stored_user(row) -> StoredUserAccount:
        return StoredUserAccount(
            username=row["username"],
            full_name=row["full_name"],
            password_hash=row["password_hash"],
            roles=json.loads(row["roles"]),
            active=row["active"],
            identity_provider=row["identity_provider"],
            external_id=row["external_id"],
            created_at=row["created_at"],
            must_change_password=row["must_change_password"],
        )

    async def subscribe(self, session_id: UUID) -> AsyncIterator[str]:
        if not self.redis:
            return
        pubsub = self.redis.pubsub()
        await pubsub.subscribe(f"session-updates:{session_id}")
        try:
            async for message in pubsub.listen():
                if message["type"] == "message":
                    yield str(message["data"])
        finally:
            await pubsub.unsubscribe(f"session-updates:{session_id}")
            await pubsub.aclose()
