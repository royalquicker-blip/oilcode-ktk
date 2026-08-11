from __future__ import annotations

import json

import httpx
import pytest

from oilcode.domain import CreateUserRequest, StoredUserAccount
from oilcode.keycloak_admin import KeycloakAdminClient, KeycloakAdminError
from oilcode.store import MemoryStore


def _client(handler) -> KeycloakAdminClient:
    return KeycloakAdminClient(
        server_url="https://keycloak.example",
        realm="oilcode",
        client_id="oilcode-user-provisioner",
        client_secret="secret",
        transport=httpx.MockTransport(handler),
    )


@pytest.mark.asyncio
async def test_creates_keycloak_user_with_temporary_password_and_realm_role() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path.endswith("/protocol/openid-connect/token"):
            return httpx.Response(200, json={"access_token": "service-token", "expires_in": 60})
        assert request.headers["Authorization"] == "Bearer service-token"
        if request.method == "POST" and request.url.path.endswith("/users"):
            return httpx.Response(
                201,
                headers={"Location": "https://keycloak.example/admin/realms/oilcode/users/kc-42"},
            )
        if request.method == "GET" and request.url.path.endswith("/roles/operator"):
            return httpx.Response(200, json={"id": "role-1", "name": "operator"})
        if request.method == "POST" and request.url.path.endswith("/role-mappings/realm"):
            return httpx.Response(204)
        raise AssertionError(f"unexpected request: {request.method} {request.url}")

    account = await _client(handler).create_user(
        CreateUserRequest(
            username="operator.ivanov",
            full_name="Иванов Иван Иванович",
            password="temporary-Pass1",
            roles=["operator"],
        )
    )

    assert account.identity_provider == "keycloak"
    assert account.external_id == "kc-42"
    assert account.password_hash == ""
    create_payload = json.loads(requests[1].content)
    assert create_payload["credentials"] == [
        {"type": "password", "value": "temporary-Pass1", "temporary": True}
    ]
    assert create_payload["requiredActions"] == ["UPDATE_PASSWORD"]
    assert json.loads(requests[-1].content) == [{"id": "role-1", "name": "operator"}]


@pytest.mark.asyncio
async def test_rolls_back_keycloak_user_when_role_is_missing() -> None:
    deleted: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/protocol/openid-connect/token"):
            return httpx.Response(200, json={"access_token": "token", "expires_in": 60})
        if request.method == "POST" and request.url.path.endswith("/users"):
            return httpx.Response(201, headers={"Location": f"{request.url}/kc-7"})
        if request.method == "GET" and "/roles/" in request.url.path:
            return httpx.Response(404)
        if request.method == "DELETE":
            deleted.append(request.url.path)
            return httpx.Response(204)
        raise AssertionError(f"unexpected request: {request.method} {request.url}")

    with pytest.raises(KeycloakAdminError, match="role is missing"):
        await _client(handler).create_user(
            CreateUserRequest(
                username="operator.test",
                full_name="Тестовый Оператор",
                password="temporary-Pass1",
                roles=["operator"],
            )
        )

    assert deleted == ["/admin/realms/oilcode/users/kc-7"]


@pytest.mark.asyncio
async def test_lists_only_keycloak_users_with_oilcode_roles() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/protocol/openid-connect/token"):
            return httpx.Response(200, json={"access_token": "token", "expires_in": 60})
        if request.url.path.endswith("/users"):
            return httpx.Response(
                200,
                json=[
                    {
                        "id": "kc-1",
                        "username": "operator.one",
                        "firstName": "Fallback Name",
                        "enabled": True,
                        "createdTimestamp": 1_786_377_600_000,
                        "attributes": {"oilcode_full_name": ["Петров Пётр"]},
                    },
                    {"id": "kc-2", "username": "unrelated", "enabled": True},
                    {
                        "id": "kc-service",
                        "username": "service-account",
                        "serviceAccountClientId": "internal-client",
                    },
                ],
            )
        if request.url.path.endswith("/kc-1/role-mappings/realm/composite"):
            return httpx.Response(200, json=[{"name": "operator"}])
        if request.url.path.endswith("/kc-2/role-mappings/realm/composite"):
            return httpx.Response(200, json=[{"name": "offline_access"}])
        raise AssertionError(f"unexpected request: {request.method} {request.url}")

    accounts = await _client(handler).list_users()

    assert len(accounts) == 1
    assert accounts[0].username == "operator.one"
    assert accounts[0].full_name == "Петров Пётр"
    assert [role.value for role in accounts[0].roles] == ["operator"]


@pytest.mark.asyncio
async def test_directory_sync_deactivates_removed_keycloak_users_only() -> None:
    store = MemoryStore()
    await store.upsert_user(
        StoredUserAccount(
            username="local-admin",
            full_name="Локальный администратор",
            roles=["admin"],
            password_hash="hash",
        )
    )
    await store.upsert_user(
        StoredUserAccount(
            username="removed-user",
            full_name="Удалённый пользователь",
            roles=["operator"],
            identity_provider="keycloak",
            external_id="kc-old",
        )
    )
    current = StoredUserAccount(
        username="current-user",
        full_name="Активный пользователь",
        roles=["operator"],
        identity_provider="keycloak",
        external_id="kc-current",
    )

    await store.sync_users("keycloak", [current])

    assert (await store.get_user("local-admin")).active is True
    assert (await store.get_user("removed-user")).active is False
    assert (await store.get_user("current-user")).active is True
