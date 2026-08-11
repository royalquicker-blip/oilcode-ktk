#!/usr/bin/env python3
"""Black-box smoke test through the public nginx endpoint."""

from __future__ import annotations

import json
import sys
from urllib.error import HTTPError
from urllib.request import Request, urlopen

BASE_URL = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://localhost:8080"


def request(
    path: str,
    *,
    method: str = "GET",
    token: str | None = None,
    payload: dict | None = None,
    expected: int = 200,
) -> dict | list | str:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    body = json.dumps(payload).encode() if payload is not None else None
    try:
        with urlopen(
            Request(f"{BASE_URL}{path}", data=body, headers=headers, method=method),
            timeout=10,
        ) as response:
            status = response.status
            content = response.read().decode()
    except HTTPError as error:
        status = error.code
        content = error.read().decode()
    if status != expected:
        raise SystemExit(
            f"{method} {path}: expected {expected}, got {status}: {content}"
        )
    if not content:
        return ""
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        return content


def login(username: str, password: str) -> str:
    result = request(
        "/api/v1/auth/login",
        method="POST",
        payload={"username": username, "password": password},
    )
    assert isinstance(result, dict)
    return str(result["access_token"])


if __name__ == "__main__":
    health = request("/healthz")
    if health != "ok\n":
        raise SystemExit(f"unexpected web health response: {health!r}")

    instructor = login("instructor", "instructor123")
    operator = login("operator", "operator123")
    admin = login("admin", "admin123")
    methodologist = login("methodologist", "methodologist123")
    scenarios = request("/api/v1/scenarios", token=instructor)
    assert isinstance(scenarios, list) and len(scenarios) == 15

    users = request("/api/v1/users", token=admin)
    assert isinstance(users, list)
    if not any(item["username"] == "smoke-operator" for item in users):
        created_user = request(
            "/api/v1/users",
            method="POST",
            token=admin,
            payload={
                "username": "smoke-operator",
                "full_name": "Проверочный Оператор",
                "password": "smoke-password",
                "roles": ["operator"],
            },
            expected=201,
        )
        assert isinstance(created_user, dict)
    synchronized_users = request(
        "/api/v1/users/sync",
        method="POST",
        token=admin,
    )
    assert isinstance(synchronized_users, list)
    assert any(item["username"] == "smoke-operator" for item in synchronized_users)

    request(
        "/api/v1/sessions",
        method="POST",
        token=operator,
        payload={"scenario_id": "EMR-01", "trainee_id": "operator"},
        expected=403,
    )

    session_ids: list[str] = []
    for scenario_id in ("EMR-01", "EMR-02", "NRM-01"):
        session = request(
            "/api/v1/sessions",
            method="POST",
            token=instructor,
            payload={"scenario_id": scenario_id, "trainee_id": "operator"},
            expected=201,
        )
        assert isinstance(session, dict)
        session_ids.append(str(session["id"]))
    if len(set(session_ids)) != 3:
        raise SystemExit("session isolation failed")

    foreign_session = request(
        "/api/v1/sessions",
        method="POST",
        token=instructor,
        payload={"scenario_id": "EMR-03", "trainee_id": "smoke-operator"},
        expected=201,
    )
    assert isinstance(foreign_session, dict)
    request(
        f"/api/v1/sessions/{foreign_session['id']}",
        token=operator,
        expected=403,
    )

    session_id = session_ids[0]
    request(
        f"/api/v1/sessions/{session_id}/control",
        method="POST",
        token=instructor,
        payload={"status": "running"},
    )
    updated = request(
        f"/api/v1/sessions/{session_id}/commands",
        method="POST",
        token=operator,
        payload={"action": "acknowledge_alarm"},
    )
    assert isinstance(updated, dict) and updated["events"]
    report = request(
        f"/api/v1/sessions/{session_id}/complete",
        method="POST",
        token=instructor,
    )
    assert isinstance(report, dict) and "total_score" in report
    persisted = request(f"/api/v1/sessions/{session_id}", token=instructor)
    assert isinstance(persisted, dict)
    assert persisted["assessment_report"]["total_score"] == report["total_score"]
    methodologist_sessions = request("/api/v1/sessions", token=methodologist)
    assert isinstance(methodologist_sessions, list)
    assert any(item["id"] == session_id for item in methodologist_sessions)
    request(
        f"/api/v1/sessions/{session_id}/control",
        method="POST",
        token=methodologist,
        payload={"status": "paused"},
        expected=403,
    )
    explanation = request(
        f"/api/v1/sessions/{session_id}/ai/explanation",
        method="POST",
        token=operator,
    )
    assert isinstance(explanation, dict)
    assert explanation["provider"] in {"llm", "deterministic_fallback"}
    assert explanation["evidence"]
    assert explanation["policy_version"] == "explain-operator-error@1"
    for cleanup_id in [*session_ids, str(foreign_session["id"])]:
        request(
            f"/api/v1/sessions/{cleanup_id}",
            method="DELETE",
            token=instructor,
            expected=204,
        )
    print(
        "SMOKE OK: health, auth, RBAC/isolation, 15 scenarios, "
        "admin users, methodologist read-only, 3 sessions, command feedback, "
        "persistent assessment, AI explanation, cleanup"
    )
