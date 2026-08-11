import pytest

from oilcode.config import Settings


def _production_keycloak_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "environment": "production",
        "auth_mode": "keycloak",
        "redis_url": "redis://redis:6379/0",
        "database_url": "postgresql://oilcode@postgres/oilcode",
        "keycloak_issuer": "https://keycloak.example/realms/oilcode",
        "keycloak_admin_client_id": "oilcode-user-provisioner",
        "keycloak_admin_client_secret": "",
    }
    values.update(overrides)
    return Settings(**values)


def test_production_keycloak_starts_without_provisioning_secret() -> None:
    settings = _production_keycloak_settings()

    settings.validate()

    assert settings.keycloak_provisioning_configured is False


def test_provisioning_secret_requires_client_id() -> None:
    settings = _production_keycloak_settings(
        keycloak_admin_client_id="",
        keycloak_admin_client_secret="configured-secret",
    )

    with pytest.raises(ValueError, match="KEYCLOAK_ADMIN_CLIENT_ID is required"):
        settings.validate()


def test_production_keycloak_requires_tls_verification() -> None:
    settings = _production_keycloak_settings(keycloak_tls_verify=False)

    with pytest.raises(ValueError, match="KEYCLOAK_TLS_VERIFY"):
        settings.validate()


def test_login_lockout_settings_must_be_positive() -> None:
    with pytest.raises(ValueError, match="LOGIN_MAX_ATTEMPTS"):
        _production_keycloak_settings(login_max_attempts=0).validate()
    with pytest.raises(ValueError, match="LOGIN_LOCKOUT_S"):
        _production_keycloak_settings(login_lockout_s=0).validate()
