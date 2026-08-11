from __future__ import annotations

import json
import os
from dataclasses import dataclass


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    environment: str = os.getenv("APP_ENV", "development")
    auth_mode: str = os.getenv("AUTH_MODE", "local")
    redis_url: str = os.getenv("REDIS_URL", "memory://")
    database_url: str = os.getenv("DATABASE_URL", "memory://")
    sim_engine_url: str = os.getenv("SIM_ENGINE_URL", "local://")
    assessor_url: str = os.getenv("ASSESSOR_URL", "local://")
    ai_orchestrator_url: str = os.getenv("AI_ORCHESTRATOR_URL", "local://")
    llm_gateway_url: str = os.getenv("LLM_GATEWAY_URL", "")
    llm_api_key: str = os.getenv("LLM_API_KEY", "")
    llm_model_alias: str = os.getenv("LLM_MODEL_ALIAS", "explanation-small")
    llm_timeout_s: float = float(os.getenv("LLM_TIMEOUT_S", "15"))
    jwt_secret: str = os.getenv("JWT_SECRET", "development-only-change-me")
    access_token_ttl_s: int = int(os.getenv("ACCESS_TOKEN_TTL_S", "28800"))
    login_max_attempts: int = int(os.getenv("LOGIN_MAX_ATTEMPTS", "5"))
    login_lockout_s: int = int(os.getenv("LOGIN_LOCKOUT_S", "900"))
    tick_interval_s: float = float(os.getenv("TICK_INTERVAL_S", "0.5"))
    bootstrap_users_json: str = os.getenv("BOOTSTRAP_USERS_JSON", "")
    keycloak_issuer: str = os.getenv("KEYCLOAK_ISSUER", "")
    keycloak_audience: str = os.getenv("KEYCLOAK_AUDIENCE", "oilcode-api")
    keycloak_roles_client_id: str = os.getenv("KEYCLOAK_ROLES_CLIENT_ID", "oilcode-api")
    keycloak_tls_verify: bool = _env_bool("KEYCLOAK_TLS_VERIFY", True)
    keycloak_ca_file: str = os.getenv("KEYCLOAK_CA_FILE", "")
    keycloak_admin_url: str = os.getenv("KEYCLOAK_ADMIN_URL", "")
    keycloak_admin_realm: str = os.getenv("KEYCLOAK_ADMIN_REALM", "")
    keycloak_admin_client_id: str = os.getenv("KEYCLOAK_ADMIN_CLIENT_ID", "")
    keycloak_admin_client_secret: str = os.getenv("KEYCLOAK_ADMIN_CLIENT_SECRET", "")
    keycloak_admin_timeout_s: float = float(os.getenv("KEYCLOAK_ADMIN_TIMEOUT_S", "10"))

    def validate(self) -> None:
        self.validate_orchestrator()
        self.validate_ai()
        if self.auth_mode not in {"local", "keycloak"}:
            raise ValueError("AUTH_MODE must be local or keycloak")
        if self.auth_mode == "keycloak" and not self.keycloak_issuer:
            raise ValueError("KEYCLOAK_ISSUER is required in keycloak auth mode")
        if (
            self.environment == "production"
            and self.auth_mode == "keycloak"
            and not self.keycloak_tls_verify
        ):
            raise ValueError("KEYCLOAK_TLS_VERIFY must not be disabled in production")
        if self.login_max_attempts <= 0:
            raise ValueError("LOGIN_MAX_ATTEMPTS must be positive")
        if self.login_lockout_s <= 0:
            raise ValueError("LOGIN_LOCKOUT_S must be positive")
        if self.keycloak_admin_client_secret and not self.keycloak_admin_client_id:
            raise ValueError(
                "KEYCLOAK_ADMIN_CLIENT_ID is required when KEYCLOAK_ADMIN_CLIENT_SECRET is set"
            )
        if self.keycloak_admin_timeout_s <= 0:
            raise ValueError("KEYCLOAK_ADMIN_TIMEOUT_S must be positive")
        if self.environment == "production" and self.auth_mode == "local":
            if self.jwt_secret == "development-only-change-me" or len(self.jwt_secret) < 32:  # noqa: S105
                raise ValueError("production JWT_SECRET must contain at least 32 characters")
            if not self.bootstrap_users_json:
                raise ValueError("production BOOTSTRAP_USERS_JSON is required")

    def validate_orchestrator(self) -> None:
        if self.tick_interval_s <= 0:
            raise ValueError("TICK_INTERVAL_S must be positive")
        if self.environment == "production" and (
            self.redis_url == "memory://" or self.database_url == "memory://"
        ):
            raise ValueError("production session runtime requires Redis and PostgreSQL")

    def validate_ai(self) -> None:
        if self.llm_timeout_s <= 0:
            raise ValueError("LLM_TIMEOUT_S must be positive")

    @property
    def keycloak_provisioning_configured(self) -> bool:
        return bool(
            self.auth_mode == "keycloak"
            and self.keycloak_admin_client_id
            and self.keycloak_admin_client_secret
        )

    def keycloak_admin_endpoint(self) -> tuple[str, str]:
        marker = "/realms/"
        if marker not in self.keycloak_issuer:
            raise ValueError(
                "KEYCLOAK_ISSUER must contain /realms/<realm> or explicit "
                "admin URL/realm is required"
            )
        issuer_server_url, issuer_realm = self.keycloak_issuer.rstrip("/").rsplit(marker, 1)
        return (
            (self.keycloak_admin_url or issuer_server_url).rstrip("/"),
            self.keycloak_admin_realm or issuer_realm,
        )

    def bootstrap_users(self) -> list[dict]:
        if self.bootstrap_users_json:
            return json.loads(self.bootstrap_users_json)
        return [
            {
                "username": "operator",
                "full_name": "Оператор учебной установки",
                "password": "operator123",
                "roles": ["operator"],
            },
            {
                "username": "instructor",
                "full_name": "Инструктор КТК",
                "password": "instructor123",
                "roles": ["instructor"],
            },
            {
                "username": "admin",
                "full_name": "Администратор системы",
                "password": "admin123",
                "roles": ["admin"],
            },
            {
                "username": "methodologist",
                "full_name": "Методолог учебного центра",
                "password": "methodologist123",
                "roles": ["methodologist"],
            },
            {
                "username": "auditor",
                "full_name": "Аудитор",
                "password": "auditor123",
                "roles": ["auditor"],
            },
        ]
