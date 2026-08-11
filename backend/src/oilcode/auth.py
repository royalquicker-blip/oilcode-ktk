from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import ssl
import time
from dataclasses import dataclass
from typing import Protocol

import jwt
from jwt import PyJWKClient

from oilcode.config import Settings
from oilcode.domain import Role, User


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode()


def _b64decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"scrypt${_b64encode(salt)}${_b64encode(digest)}"


def verify_password(password: str, encoded: str) -> bool:
    algorithm, salt, expected = encoded.split("$", 2)
    if algorithm != "scrypt":
        return False
    actual = hash_password(password, _b64decode(salt)).split("$", 2)[2]
    return hmac.compare_digest(actual, expected)


_SPECIAL_CHARS = set("!@#$%^&*()-_=+[]{};:,.<>/?|~`\"'\\")


def validate_password_strength(password: str, username: str | None = None) -> None:
    """Enforce the local password-complexity policy (НМД ГПН М-15.02.02.04.01-07)."""
    if username and username.strip().lower() in password.lower():
        raise ValueError("password must not contain the username")
    character_classes = sum(
        [
            any(char.islower() for char in password),
            any(char.isupper() for char in password),
            any(char.isdigit() for char in password),
            any(char in _SPECIAL_CHARS for char in password),
        ]
    )
    if character_classes < 3:
        raise ValueError(
            "password must combine at least 3 of: lowercase letters, uppercase letters, "
            "digits, special characters"
        )


@dataclass
class UserRecord:
    username: str
    password_hash: str
    roles: list[Role]
    full_name: str
    active: bool = True
    must_change_password: bool = False


class TokenAuthenticator(Protocol):
    def decode_token(self, token: str) -> User: ...


class AuthManager:
    def __init__(self, secret: str, ttl_s: int, users: list[dict]) -> None:
        self.secret = secret.encode()
        self.ttl_s = ttl_s
        self.users: dict[str, UserRecord] = {}
        for item in users:
            password_hash = item.get("password_hash")
            if not password_hash:
                password_hash = hash_password(item["password"])
            record = UserRecord(
                username=item["username"],
                password_hash=password_hash,
                roles=[Role(role) for role in item["roles"]],
                full_name=item.get("full_name", item["username"]),
                active=item.get("active", True),
                must_change_password=item.get("must_change_password", False),
            )
            self.users[record.username] = record

    def upsert_record(self, record: UserRecord) -> None:
        self.users[record.username] = record

    def authenticate(self, username: str, password: str) -> User | None:
        record = self.users.get(username)
        if not record or not record.active or not verify_password(password, record.password_hash):
            return None
        return User(
            username=record.username,
            roles=record.roles,
            full_name=record.full_name,
            must_change_password=record.must_change_password,
        )

    def change_password(self, username: str, current_password: str, new_password: str) -> User:
        record = self.users.get(username)
        if (
            not record
            or not record.active
            or not verify_password(current_password, record.password_hash)
        ):
            raise ValueError("invalid credentials")
        validate_password_strength(new_password, username)
        record.password_hash = hash_password(new_password)
        record.must_change_password = False
        return User(
            username=record.username,
            roles=record.roles,
            full_name=record.full_name,
            must_change_password=False,
        )

    def issue_token(self, user: User) -> str:
        header = _b64encode(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
        payload = _b64encode(
            json.dumps(
                {
                    "sub": user.username,
                    "roles": [role.value for role in user.roles],
                    "name": user.full_name,
                    "must_change_password": user.must_change_password,
                    "iat": int(time.time()),
                    "exp": int(time.time()) + self.ttl_s,
                },
                separators=(",", ":"),
            ).encode()
        )
        signature = _b64encode(
            hmac.new(self.secret, f"{header}.{payload}".encode(), hashlib.sha256).digest()
        )
        return f"{header}.{payload}.{signature}"

    def decode_token(self, token: str) -> User:
        try:
            header, payload, signature = token.split(".")
            expected = _b64encode(
                hmac.new(self.secret, f"{header}.{payload}".encode(), hashlib.sha256).digest()
            )
            if not hmac.compare_digest(expected, signature):
                raise ValueError("invalid signature")
            claims = json.loads(_b64decode(payload))
            if claims["exp"] < time.time():
                raise ValueError("token expired")
            return User(
                username=claims["sub"],
                roles=[Role(role) for role in claims["roles"]],
                full_name=claims.get("name", claims["sub"]),
                must_change_password=claims.get("must_change_password", False),
            )
        except (KeyError, ValueError, json.JSONDecodeError) as exc:
            raise ValueError("invalid token") from exc


class KeycloakAuthManager:
    def __init__(
        self,
        issuer: str,
        audience: str,
        roles_client_id: str,
        tls_verify: bool = True,
        ca_file: str = "",
    ) -> None:
        self.issuer = issuer.rstrip("/")
        self.audience = audience
        self.roles_client_id = roles_client_id
        if ca_file:
            ssl_context = ssl.create_default_context(cafile=ca_file)
        elif tls_verify:
            ssl_context = None
        else:
            # Opt-in only via KEYCLOAK_TLS_VERIFY=false; blocked in production by
            # Settings.validate().
            ssl_context = ssl._create_unverified_context()  # noqa: S323
        self.jwks = PyJWKClient(
            f"{self.issuer}/protocol/openid-connect/certs",
            ssl_context=ssl_context,
        )

    def decode_token(self, token: str) -> User:
        try:
            signing_key = self.jwks.get_signing_key_from_jwt(token)
            claims = jwt.decode(
                token,
                signing_key.key,
                algorithms=["RS256"],
                audience=self.audience,
                issuer=self.issuer,
            )
            role_names = set(claims.get("realm_access", {}).get("roles", []))
            role_names.update(
                claims.get("resource_access", {}).get(self.roles_client_id, {}).get("roles", [])
            )
            roles = [role for role in Role if role.value in role_names]
            username = claims.get("preferred_username") or claims.get("sub")
            if not username or not roles:
                raise ValueError("token has no OilCode identity or roles")
            return User(
                username=str(username),
                roles=roles,
                full_name=str(claims.get("name") or username),
            )
        except Exception as exc:
            raise ValueError("invalid token") from exc


def build_authenticator(settings: Settings) -> TokenAuthenticator:
    if settings.auth_mode == "keycloak":
        return KeycloakAuthManager(
            issuer=settings.keycloak_issuer,
            audience=settings.keycloak_audience,
            roles_client_id=settings.keycloak_roles_client_id,
            tls_verify=settings.keycloak_tls_verify,
            ca_file=settings.keycloak_ca_file,
        )
    return AuthManager(
        settings.jwt_secret,
        settings.access_token_ttl_s,
        settings.bootstrap_users(),
    )
