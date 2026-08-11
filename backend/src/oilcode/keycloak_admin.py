from __future__ import annotations

import asyncio
import ssl
import time
from datetime import UTC, datetime
from urllib.parse import quote

import httpx

from oilcode.config import Settings
from oilcode.domain import CreateUserRequest, Role, StoredUserAccount


class KeycloakAdminError(RuntimeError):
    """Safe, user-facing failure from the identity provider."""


class KeycloakConflictError(KeycloakAdminError):
    pass


class KeycloakAdminClient:
    def __init__(
        self,
        *,
        server_url: str,
        realm: str,
        client_id: str,
        client_secret: str,
        timeout_s: float = 10,
        tls_verify: bool = True,
        ca_file: str = "",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.server_url = server_url.rstrip("/")
        self.realm = realm
        self.client_id = client_id
        self.client_secret = client_secret
        self.timeout_s = timeout_s
        self.transport = transport
        self._access_token = ""
        self._token_expires_at = 0.0
        self._token_lock = asyncio.Lock()
        if ca_file:
            self._verify: bool | ssl.SSLContext = ssl.create_default_context(cafile=ca_file)
        else:
            self._verify = tls_verify

    @classmethod
    def from_settings(cls, settings: Settings) -> KeycloakAdminClient | None:
        if not settings.keycloak_provisioning_configured:
            return None
        server_url, realm = settings.keycloak_admin_endpoint()
        return cls(
            server_url=server_url,
            realm=realm,
            client_id=settings.keycloak_admin_client_id,
            client_secret=settings.keycloak_admin_client_secret,
            timeout_s=settings.keycloak_admin_timeout_s,
            tls_verify=settings.keycloak_tls_verify,
            ca_file=settings.keycloak_ca_file,
        )

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            timeout=self.timeout_s,
            verify=self._verify,
            transport=self.transport,
        )

    async def _token(self, *, force: bool = False) -> str:
        if not force and self._access_token and time.monotonic() < self._token_expires_at:
            return self._access_token
        async with self._token_lock:
            if not force and self._access_token and time.monotonic() < self._token_expires_at:
                return self._access_token
            try:
                async with self._client() as client:
                    response = await client.post(
                        f"{self.server_url}/realms/{quote(self.realm, safe='')}"
                        "/protocol/openid-connect/token",
                        data={
                            "grant_type": "client_credentials",
                            "client_id": self.client_id,
                            "client_secret": self.client_secret,
                        },
                    )
                response.raise_for_status()
                payload = response.json()
                self._access_token = str(payload["access_token"])
                expires_in = max(1, int(payload.get("expires_in", 60)))
                self._token_expires_at = time.monotonic() + max(1, expires_in - 15)
                return self._access_token
            except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
                raise KeycloakAdminError("Keycloak service account authentication failed") from exc

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json: object | None = None,
        params: dict[str, object] | None = None,
        retry_auth: bool = True,
    ) -> httpx.Response:
        token = await self._token()
        try:
            async with self._client() as client:
                response = await client.request(
                    method,
                    f"{self.server_url}{path}",
                    headers={"Authorization": f"Bearer {token}"},
                    json=json,
                    params=params,
                )
        except httpx.HTTPError as exc:
            raise KeycloakAdminError("Keycloak Admin API is unavailable") from exc
        if response.status_code == 401 and retry_auth:
            await self._token(force=True)
            return await self._request(
                method,
                path,
                json=json,
                params=params,
                retry_auth=False,
            )
        return response

    @property
    def _users_path(self) -> str:
        return f"/admin/realms/{quote(self.realm, safe='')}/users"

    async def create_user(self, request: CreateUserRequest) -> StoredUserAccount:
        payload = {
            "username": request.username,
            "firstName": request.full_name,
            "enabled": True,
            "attributes": {"oilcode_full_name": [request.full_name]},
            "credentials": [{"type": "password", "value": request.password, "temporary": True}],
            "requiredActions": ["UPDATE_PASSWORD"],
        }
        response = await self._request("POST", self._users_path, json=payload)
        if response.status_code == 409:
            raise KeycloakConflictError("username already exists")
        if response.status_code != 201:
            raise KeycloakAdminError(
                f"Keycloak rejected user creation with status {response.status_code}"
            )

        external_id = response.headers.get("Location", "").rstrip("/").rsplit("/", 1)[-1]
        if not external_id:
            external_id = await self._find_user_id(request.username)
        try:
            role_representations = []
            for role in request.roles:
                role_response = await self._request(
                    "GET",
                    f"/admin/realms/{quote(self.realm, safe='')}/roles/"
                    f"{quote(role.value, safe='')}",
                )
                if role_response.status_code == 404:
                    raise KeycloakAdminError(f"OilCode role is missing in Keycloak: {role.value}")
                if role_response.status_code != 200:
                    raise KeycloakAdminError(
                        f"Keycloak role lookup failed with status {role_response.status_code}"
                    )
                role_representations.append(role_response.json())
            mapping = await self._request(
                "POST",
                f"{self._users_path}/{quote(external_id, safe='')}/role-mappings/realm",
                json=role_representations,
            )
            if mapping.status_code != 204:
                raise KeycloakAdminError(
                    f"Keycloak role assignment failed with status {mapping.status_code}"
                )
        except Exception:
            await self.delete_user(external_id, ignore_errors=True)
            raise

        return StoredUserAccount(
            username=request.username,
            full_name=request.full_name,
            roles=request.roles,
            active=True,
            identity_provider="keycloak",
            external_id=external_id,
            password_hash="",
        )

    async def _find_user_id(self, username: str) -> str:
        response = await self._request(
            "GET",
            self._users_path,
            params={"username": username, "exact": "true", "max": 2},
        )
        if response.status_code != 200:
            raise KeycloakAdminError("Keycloak did not return the created user")
        matches = response.json()
        if len(matches) != 1 or not matches[0].get("id"):
            raise KeycloakAdminError("Keycloak returned an ambiguous created user")
        return str(matches[0]["id"])

    async def delete_user(self, external_id: str, *, ignore_errors: bool = False) -> None:
        try:
            response = await self._request(
                "DELETE", f"{self._users_path}/{quote(external_id, safe='')}"
            )
            if response.status_code not in {204, 404}:
                raise KeycloakAdminError(
                    f"Keycloak user cleanup failed with status {response.status_code}"
                )
        except KeycloakAdminError:
            if not ignore_errors:
                raise

    async def list_users(self) -> list[StoredUserAccount]:
        raw_users: list[dict] = []
        first = 0
        page_size = 100
        while True:
            response = await self._request(
                "GET",
                self._users_path,
                params={"first": first, "max": page_size, "briefRepresentation": "false"},
            )
            if response.status_code != 200:
                raise KeycloakAdminError(
                    f"Keycloak user synchronization failed with status {response.status_code}"
                )
            page = response.json()
            raw_users.extend(page)
            if len(page) < page_size:
                break
            first += page_size

        users: list[StoredUserAccount] = []
        for item in raw_users:
            external_id = str(item.get("id") or "")
            username = str(item.get("username") or "")
            if not external_id or not username or item.get("serviceAccountClientId"):
                continue
            roles_response = await self._request(
                "GET",
                f"{self._users_path}/{quote(external_id, safe='')}/role-mappings/realm/composite",
            )
            if roles_response.status_code != 200:
                raise KeycloakAdminError(
                    f"Keycloak role synchronization failed with status {roles_response.status_code}"
                )
            role_names = {str(role.get("name")) for role in roles_response.json()}
            roles = [role for role in Role if role.value in role_names]
            if not roles:
                continue
            attributes = item.get("attributes") or {}
            stored_name = attributes.get("oilcode_full_name") or []
            full_name = (
                str(stored_name[0]) if stored_name else str(item.get("firstName") or username)
            )
            created_ms = item.get("createdTimestamp")
            created_at = (
                datetime.fromtimestamp(float(created_ms) / 1000, tz=UTC)
                if created_ms is not None
                else datetime.now(UTC)
            )
            users.append(
                StoredUserAccount(
                    username=username,
                    full_name=full_name,
                    roles=roles,
                    active=bool(item.get("enabled", True)),
                    identity_provider="keycloak",
                    external_id=external_id,
                    password_hash="",
                    created_at=created_at,
                )
            )
        return users
