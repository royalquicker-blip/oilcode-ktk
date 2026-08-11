from types import SimpleNamespace

import pytest

from oilcode.auth import (
    AuthManager,
    KeycloakAuthManager,
    hash_password,
    validate_password_strength,
    verify_password,
)


def test_password_hash_and_token_round_trip() -> None:
    encoded = hash_password("secret")
    assert verify_password("secret", encoded)
    assert not verify_password("wrong", encoded)

    manager = AuthManager(
        "a" * 32,
        60,
        [{"username": "operator", "password": "secret", "roles": ["operator"]}],
    )
    user = manager.authenticate("operator", "secret")
    assert user is not None
    assert manager.decode_token(manager.issue_token(user)) == user


def test_rejects_tampered_token() -> None:
    manager = AuthManager(
        "b" * 32,
        60,
        [{"username": "operator", "password": "secret", "roles": ["operator"]}],
    )
    user = manager.authenticate("operator", "secret")
    assert user is not None
    token = manager.issue_token(user)
    with pytest.raises(ValueError):
        manager.decode_token(token + "x")


@pytest.mark.parametrize(
    "password",
    ["alllowercase", "alllowercase1", "ALLUPPERCASE1", "12345678"],
)
def test_rejects_weak_passwords(password: str) -> None:
    with pytest.raises(ValueError):
        validate_password_strength(password)


def test_rejects_password_containing_username() -> None:
    with pytest.raises(ValueError, match="username"):
        validate_password_strength("operator-Pass1", "operator")


def test_accepts_strong_password() -> None:
    validate_password_strength("Correct-Horse1", "operator")


def test_change_password_updates_hash_and_clears_must_change_flag() -> None:
    manager = AuthManager(
        "c" * 32,
        60,
        [{"username": "operator", "password": "Original-Pass1", "roles": ["operator"]}],
    )
    manager.users["operator"].must_change_password = True

    updated = manager.change_password("operator", "Original-Pass1", "Brand-New-Pass2")

    assert updated.must_change_password is False
    assert manager.authenticate("operator", "Brand-New-Pass2") is not None
    assert manager.authenticate("operator", "Original-Pass1") is None


def test_change_password_rejects_wrong_current_password() -> None:
    manager = AuthManager(
        "d" * 32,
        60,
        [{"username": "operator", "password": "Original-Pass1", "roles": ["operator"]}],
    )
    with pytest.raises(ValueError):
        manager.change_password("operator", "wrong-current", "Brand-New-Pass2")


def test_change_password_rejects_weak_new_password() -> None:
    manager = AuthManager(
        "e" * 32,
        60,
        [{"username": "operator", "password": "Original-Pass1", "roles": ["operator"]}],
    )
    with pytest.raises(ValueError):
        manager.change_password("operator", "Original-Pass1", "weak")


def test_keycloak_roles_are_read_from_realm_and_client(monkeypatch) -> None:
    manager = KeycloakAuthManager(
        "https://keycloak.example/realms/oilcode",
        "oilcode-api",
        "oilcode-api",
    )
    manager.jwks = SimpleNamespace(
        get_signing_key_from_jwt=lambda _: SimpleNamespace(key="public-key")
    )
    monkeypatch.setattr(
        "oilcode.auth.jwt.decode",
        lambda *args, **kwargs: {
            "preferred_username": "operator01",
            "realm_access": {"roles": ["operator", "unrelated"]},
            "resource_access": {"oilcode-api": {"roles": ["instructor"]}},
        },
    )

    user = manager.decode_token("header.payload.signature")

    assert user.username == "operator01"
    assert {role.value for role in user.roles} == {"operator", "instructor"}
