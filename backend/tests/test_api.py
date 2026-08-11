import pytest
from fastapi import WebSocketDisconnect
from fastapi.testclient import TestClient

import oilcode.api_app as api_app_module
from oilcode.api_app import _automatic_completion_reason, app, store
from oilcode.domain import (
    CompletionReason,
    CreateUserRequest,
    StoredUserAccount,
    TrainingSession,
    User,
)
from oilcode.scenarios import initial_state, scenario_by_id
from oilcode.store import MemoryStore


def _token(client: TestClient, username: str, password: str) -> str:
    response = client.post("/v1/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200
    return response.json()["access_token"]


class FakeRequest:
    headers: dict = {}
    client = None


def test_role_separation_and_three_isolated_sessions() -> None:
    with TestClient(app) as client:
        operator = _token(client, "operator", "operator123")
        instructor = _token(client, "instructor", "instructor123")
        operator_headers = {"Authorization": f"Bearer {operator}"}
        instructor_headers = {"Authorization": f"Bearer {instructor}"}

        denied = client.post(
            "/v1/sessions",
            headers=operator_headers,
            json={"scenario_id": "EMR-01", "trainee_id": "operator"},
        )
        assert denied.status_code == 403

        session_ids = []
        for scenario_id in ("EMR-01", "EMR-02", "NRM-01"):
            created = client.post(
                "/v1/sessions",
                headers=instructor_headers,
                json={"scenario_id": scenario_id, "trainee_id": "operator"},
            )
            assert created.status_code == 201
            session_ids.append(created.json()["id"])

        assert len(set(session_ids)) == 3
        sessions = client.get("/v1/sessions", headers=instructor_headers).json()
        assert {item["id"] for item in sessions}.issuperset(session_ids)


def test_session_command_and_assessment_flow() -> None:
    with TestClient(app) as client:
        instructor = _token(client, "instructor", "instructor123")
        operator = _token(client, "operator", "operator123")
        instructor_headers = {"Authorization": f"Bearer {instructor}"}
        operator_headers = {"Authorization": f"Bearer {operator}"}

        session = client.post(
            "/v1/sessions",
            headers=instructor_headers,
            json={"scenario_id": "EMR-01", "trainee_id": "operator"},
        ).json()
        session_id = session["id"]
        started = client.post(
            f"/v1/sessions/{session_id}/control",
            headers=instructor_headers,
            json={"status": "running"},
        )
        assert started.status_code == 200

        command = client.post(
            f"/v1/sessions/{session_id}/commands",
            headers=operator_headers,
            json={"action": "acknowledge_alarm"},
        )
        assert command.status_code == 200
        assert command.json()["events"][0]["action"] == "acknowledge_alarm"
        assert command.json()["command_feedback"]["effects"] == []

        report = client.post(f"/v1/sessions/{session_id}/complete", headers=instructor_headers)
        assert report.status_code == 200
        assert "total_score" in report.json()
        explanation = client.post(
            f"/v1/sessions/{session_id}/ai/explanation",
            headers=operator_headers,
        )
        assert explanation.status_code == 200
        assert explanation.json()["provider"] == "deterministic_fallback"
        assert explanation.json()["evidence"]
        assert any(
            str(request.session_id) == session_id
            for request, _ in getattr(store, "ai_interactions", [])
        )
        persisted = client.get(f"/v1/sessions/{session_id}", headers=instructor_headers).json()
        assert persisted["assessment_report"]["total_score"] == report.json()["total_score"]


def test_training_mode_returns_feedback_and_auto_completes_on_success() -> None:
    with TestClient(app) as client:
        operator = _token(client, "operator", "operator123")
        operator_headers = {"Authorization": f"Bearer {operator}"}
        session = client.post(
            "/v1/sessions/self",
            headers=operator_headers,
            json={"scenario_id": "NRM-03"},
        ).json()
        session_id = session["id"]
        assert session["status"] == "running"
        assert session["mode"] == "training"
        assert session["trainee_id"] == "operator"

        for action in (
            "verify_instrument",
            "request_field_check",
            "start_backup_pump",
            "stop_feed_pump",
        ):
            response = client.post(
                f"/v1/sessions/{session_id}/commands",
                headers=operator_headers,
                json={"action": action},
            )
            assert response.status_code == 200
            update = response.json()

        assert update["status"] == "completed"
        assert update["completion_reason"] == "success"
        assert update["assessment_report"]["ready"] is True
        assert update["command_feedback"]["accepted"] is True


def test_operator_cannot_start_combat_session_for_self() -> None:
    with TestClient(app) as client:
        operator = _token(client, "operator", "operator123")
        headers = {"Authorization": f"Bearer {operator}"}
        response = client.post(
            "/v1/sessions",
            headers=headers,
            json={"scenario_id": "EMR-01", "trainee_id": "operator", "mode": "combat"},
        )
        assert response.status_code == 403


def test_combat_mode_hides_hint_and_critical_action_auto_completes() -> None:
    with TestClient(app) as client:
        instructor = _token(client, "instructor", "instructor123")
        operator = _token(client, "operator", "operator123")
        instructor_headers = {"Authorization": f"Bearer {instructor}"}
        operator_headers = {"Authorization": f"Bearer {operator}"}
        session = client.post(
            "/v1/sessions",
            headers=instructor_headers,
            json={
                "scenario_id": "NRM-03",
                "trainee_id": "operator",
                "mode": "combat",
            },
        ).json()
        client.post(
            f"/v1/sessions/{session['id']}/control",
            headers=instructor_headers,
            json={"status": "running"},
        )
        update = client.post(
            f"/v1/sessions/{session['id']}/commands",
            headers=operator_headers,
            json={"action": "emergency_shutdown"},
        ).json()

        assert update["status"] == "completed"
        assert update["completion_reason"] == "critical_action"
        assert update["assessment_report"]["ready"] is False
        assert update["command_feedback"]["next_hint"] is None


def test_session_auto_completion_timeout_has_grace_period() -> None:
    scenario = scenario_by_id("EMR-02")
    session = TrainingSession(
        scenario_id=scenario.id,
        trainee_id="operator",
        instructor_id="instructor",
        state=initial_state(scenario),
    )
    session.state.elapsed_s = 119.5
    assert _automatic_completion_reason(session, scenario, []) is None
    session.state.elapsed_s = 120
    assert _automatic_completion_reason(session, scenario, []) == CompletionReason.TIMEOUT


def test_operator_cannot_read_or_control_another_trainee_session() -> None:
    with TestClient(app) as client:
        admin = _token(client, "admin", "admin123")
        instructor = _token(client, "instructor", "instructor123")
        operator = _token(client, "operator", "operator123")
        instructor_headers = {"Authorization": f"Bearer {instructor}"}
        operator_headers = {"Authorization": f"Bearer {operator}"}
        created_user = client.post(
            "/v1/users",
            headers={"Authorization": f"Bearer {admin}"},
            json={
                "username": "another-operator",
                "full_name": "Другой оператор",
                "password": "operator-456",
                "roles": ["operator"],
            },
        )
        assert created_user.status_code == 201

        session = client.post(
            "/v1/sessions",
            headers=instructor_headers,
            json={"scenario_id": "EMR-01", "trainee_id": "another-operator"},
        ).json()
        session_id = session["id"]
        client.post(
            f"/v1/sessions/{session_id}/control",
            headers=instructor_headers,
            json={"status": "running"},
        )

        assert client.get(f"/v1/sessions/{session_id}", headers=operator_headers).status_code == 403
        assert (
            client.post(
                f"/v1/sessions/{session_id}/commands",
                headers=operator_headers,
                json={"action": "acknowledge_alarm"},
            ).status_code
            == 403
        )
        listed = client.get("/v1/sessions", headers=operator_headers).json()
        assert all(item["trainee_id"] == "operator" for item in listed)


def test_admin_creates_user_and_instructor_can_assign_training() -> None:
    with TestClient(app) as client:
        admin = _token(client, "admin", "admin123")
        instructor = _token(client, "instructor", "instructor123")
        admin_headers = {"Authorization": f"Bearer {admin}"}
        instructor_headers = {"Authorization": f"Bearer {instructor}"}

        created = client.post(
            "/v1/users",
            headers=admin_headers,
            json={
                "username": "operator02",
                "full_name": "Петров Пётр Сергеевич",
                "password": "safe-password-02",
                "roles": ["operator"],
            },
        )
        assert created.status_code == 201
        assert "password" not in created.json()
        assert created.json()["must_change_password"] is True
        duplicate = client.post(
            "/v1/users",
            headers=admin_headers,
            json={
                "username": "operator02",
                "full_name": "Петров Пётр Сергеевич",
                "password": "safe-password-02",
                "roles": ["operator"],
            },
        )
        assert duplicate.status_code == 409

        users = client.get("/v1/users", headers=instructor_headers)
        assert any(item["username"] == "operator02" for item in users.json())
        synchronized = client.post("/v1/users/sync", headers=admin_headers)
        assert synchronized.status_code == 200
        assert any(item["username"] == "operator02" for item in synchronized.json())
        session = client.post(
            "/v1/sessions",
            headers=instructor_headers,
            json={"scenario_id": "NRM-01", "trainee_id": "operator02"},
        )
        assert session.status_code == 201
        assert session.json()["trainee_id"] == "operator02"


def test_repeated_failed_logins_lock_the_account_and_are_audited() -> None:
    with TestClient(app) as client:
        username = "lockout-probe"
        for _ in range(5):
            response = client.post(
                "/v1/auth/login", json={"username": username, "password": "wrong-pass"}
            )
            assert response.status_code == 401

        locked = client.post(
            "/v1/auth/login", json={"username": username, "password": "wrong-pass"}
        )
        assert locked.status_code == 423

        admin = _token(client, "admin", "admin123")
        events = client.get(
            "/v1/security-events", headers={"Authorization": f"Bearer {admin}"}
        ).json()
        failures = [event for event in events if event["subject"] == username]
        assert len(failures) >= 6
        assert all(event["result"] == "failure" for event in failures)


def test_security_events_endpoint_denies_non_privileged_roles() -> None:
    with TestClient(app) as client:
        operator = _token(client, "operator", "operator123")
        denied = client.get("/v1/security-events", headers={"Authorization": f"Bearer {operator}"})
        assert denied.status_code == 403


def test_new_local_user_must_change_password_then_can_self_service_change_it() -> None:
    with TestClient(app) as client:
        admin_headers = {"Authorization": f"Bearer {_token(client, 'admin', 'admin123')}"}
        created = client.post(
            "/v1/users",
            headers=admin_headers,
            json={
                "username": "temp.employee",
                "full_name": "Временный Сотрудник",
                "password": "Temp-Initial1",
                "roles": ["operator"],
            },
        )
        assert created.status_code == 201
        assert created.json()["must_change_password"] is True

        first_login = client.post(
            "/v1/auth/login",
            json={"username": "temp.employee", "password": "Temp-Initial1"},
        )
        assert first_login.status_code == 200
        assert first_login.json()["must_change_password"] is True
        token = first_login.json()["access_token"]

        rejected = client.post(
            "/v1/auth/change-password",
            headers={"Authorization": f"Bearer {token}"},
            json={"current_password": "wrong-current", "new_password": "Brand-New-Pass2"},
        )
        assert rejected.status_code == 400

        changed = client.post(
            "/v1/auth/change-password",
            headers={"Authorization": f"Bearer {token}"},
            json={"current_password": "Temp-Initial1", "new_password": "Brand-New-Pass2"},
        )
        assert changed.status_code == 200
        assert changed.json()["must_change_password"] is False

        relogin = client.post(
            "/v1/auth/login",
            json={"username": "temp.employee", "password": "Brand-New-Pass2"},
        )
        assert relogin.status_code == 200
        assert relogin.json()["must_change_password"] is False

        old_password_rejected = client.post(
            "/v1/auth/login",
            json={"username": "temp.employee", "password": "Temp-Initial1"},
        )
        assert old_password_rejected.status_code == 401


def test_methodologist_reads_reports_but_cannot_manage_sessions() -> None:
    with TestClient(app) as client:
        instructor = _token(client, "instructor", "instructor123")
        methodologist = _token(client, "methodologist", "methodologist123")
        instructor_headers = {"Authorization": f"Bearer {instructor}"}
        methodologist_headers = {"Authorization": f"Bearer {methodologist}"}
        session = client.post(
            "/v1/sessions",
            headers=instructor_headers,
            json={"scenario_id": "EMR-01", "trainee_id": "operator"},
        ).json()
        client.post(f"/v1/sessions/{session['id']}/complete", headers=instructor_headers)

        listed = client.get("/v1/sessions", headers=methodologist_headers)
        assert listed.status_code == 200
        assert any(item["id"] == session["id"] for item in listed.json())
        denied_create = client.post(
            "/v1/sessions",
            headers=methodologist_headers,
            json={"scenario_id": "NRM-01", "trainee_id": "operator"},
        )
        denied_control = client.post(
            f"/v1/sessions/{session['id']}/control",
            headers=methodologist_headers,
            json={"status": "running"},
        )
        assert denied_create.status_code == 403
        assert denied_control.status_code == 403


@pytest.mark.asyncio
async def test_external_user_directory_degrades_without_provisioning_client(
    monkeypatch,
) -> None:
    directory_store = MemoryStore()

    class ExternalAuthenticator:
        pass

    monkeypatch.setattr(api_app_module, "auth", ExternalAuthenticator())
    monkeypatch.setattr(api_app_module, "keycloak_admin", None)
    monkeypatch.setattr(api_app_module, "store", directory_store)

    accounts = await api_app_module.users(
        User(
            username="existing.admin",
            full_name="Существующий администратор",
            roles=["admin"],
        )
    )

    assert [account.username for account in accounts] == ["existing.admin"]
    assert accounts[0].identity_provider == "keycloak"


@pytest.mark.asyncio
async def test_keycloak_provisioning_updates_local_projection(monkeypatch) -> None:
    directory_store = MemoryStore()

    class ExternalAuthenticator:
        pass

    class FakeKeycloakAdmin:
        async def create_user(self, request: CreateUserRequest) -> StoredUserAccount:
            return StoredUserAccount(
                username=request.username,
                full_name=request.full_name,
                roles=request.roles,
                identity_provider="keycloak",
                external_id="kc-created",
            )

        async def delete_user(self, external_id: str, *, ignore_errors: bool = False) -> None:
            raise AssertionError("compensation must not run on a successful projection update")

        async def list_users(self) -> list[StoredUserAccount]:
            return []

    monkeypatch.setattr(api_app_module, "auth", ExternalAuthenticator())
    monkeypatch.setattr(api_app_module, "keycloak_admin", FakeKeycloakAdmin())
    monkeypatch.setattr(api_app_module, "store", directory_store)

    account = await api_app_module.create_user(
        CreateUserRequest(
            username="keycloak.operator",
            full_name="Оператор Keycloak",
            password="temporary-Pass1",
            roles=["operator"],
        ),
        FakeRequest(),
        User(username="admin", full_name="Администратор", roles=["admin"]),
    )

    assert account.identity_provider == "keycloak"
    assert account.external_id == "kc-created"
    persisted = await directory_store.get_user("keycloak.operator")
    assert persisted is not None
    assert persisted.password_hash == ""


def test_instructor_can_delete_session_but_operator_cannot() -> None:
    with TestClient(app) as client:
        instructor = _token(client, "instructor", "instructor123")
        operator = _token(client, "operator", "operator123")
        instructor_headers = {"Authorization": f"Bearer {instructor}"}
        operator_headers = {"Authorization": f"Bearer {operator}"}
        session_id = client.post(
            "/v1/sessions",
            headers=instructor_headers,
            json={"scenario_id": "EMR-01", "trainee_id": "operator"},
        ).json()["id"]

        assert (
            client.delete(f"/v1/sessions/{session_id}", headers=operator_headers).status_code == 403
        )
        assert (
            client.delete(f"/v1/sessions/{session_id}", headers=instructor_headers).status_code
            == 204
        )
        assert (
            client.get(f"/v1/sessions/{session_id}", headers=instructor_headers).status_code == 404
        )


def test_bulk_delete_removes_only_completed_sessions() -> None:
    with TestClient(app) as client:
        instructor = _token(client, "instructor", "instructor123")
        headers = {"Authorization": f"Bearer {instructor}"}
        created_id = client.post(
            "/v1/sessions",
            headers=headers,
            json={"scenario_id": "NRM-01", "trainee_id": "operator"},
        ).json()["id"]
        completed_id = client.post(
            "/v1/sessions",
            headers=headers,
            json={"scenario_id": "EMR-02", "trainee_id": "operator"},
        ).json()["id"]
        client.post(f"/v1/sessions/{completed_id}/complete", headers=headers)

        response = client.delete("/v1/sessions", headers=headers)

        assert response.status_code == 200
        assert response.json()["deleted"] >= 1
        assert client.get(f"/v1/sessions/{created_id}", headers=headers).status_code == 200
        assert client.get(f"/v1/sessions/{completed_id}", headers=headers).status_code == 404
        client.delete(f"/v1/sessions/{created_id}", headers=headers)


def test_websocket_uses_subprotocol_auth_without_query_token() -> None:
    with TestClient(app) as client:
        instructor = _token(client, "instructor", "instructor123")
        operator = _token(client, "operator", "operator123")
        session = client.post(
            "/v1/sessions",
            headers={"Authorization": f"Bearer {instructor}"},
            json={"scenario_id": "EMR-01", "trainee_id": "operator"},
        ).json()

        with client.websocket_connect(
            f"/v1/ws/sessions/{session['id']}",
            subprotocols=["oilcode", operator],
        ) as websocket:
            websocket.send_text("subscribe")
            update = websocket.receive_json()
            assert update["id"] == session["id"]

        with (
            pytest.raises(WebSocketDisconnect),
            client.websocket_connect(
                f"/v1/ws/sessions/{session['id']}",
                subprotocols=["oilcode", "invalid-token"],
            ),
        ):
            pass


def test_ai_training_services_and_variable_feedstock_are_available() -> None:
    with TestClient(app) as client:
        instructor = _token(client, "instructor", "instructor123")
        operator = _token(client, "operator", "operator123")
        instructor_headers = {"Authorization": f"Bearer {instructor}"}
        operator_headers = {"Authorization": f"Bearer {operator}"}
        created = client.post(
            "/v1/sessions",
            headers=instructor_headers,
            json={
                "scenario_id": "EMR-05",
                "trainee_id": "operator",
                "feedstock": {
                    "name": "Тяжёлая нефть",
                    "density_kg_m3": 925,
                    "water_pct": 1.2,
                    "salt_mg_l": 240,
                    "sulfur_pct": 3.2,
                    "light_fraction_pct": 18,
                },
            },
        )
        assert created.status_code == 201
        session = created.json()
        assert session["state"]["crude_density_kg_m3"] == 925
        session_id = session["id"]

        answer = client.post(
            f"/v1/sessions/{session_id}/ai/question",
            headers=operator_headers,
            json={"question": "Почему может расти давление колонны?"},
        )
        assert answer.status_code == 200
        assert answer.json()["evidence"]

        optimization = client.get(
            f"/v1/sessions/{session_id}/optimization", headers=operator_headers
        )
        assert optimization.status_code == 200
        assert optimization.json()["safe"] is True

        warning = client.get(f"/v1/sessions/{session_id}/early-warning", headers=operator_headers)
        assert warning.status_code == 200
        assert warning.json()["horizon_s"] == 240

        profile = client.get("/v1/trainees/operator/learning-profile", headers=operator_headers)
        assert profile.status_code == 200
        assert profile.json()["trainee_id"] == "operator"


def test_ai_scenario_draft_requires_independent_review_before_publication() -> None:
    with TestClient(app) as client:
        methodologist = _token(client, "methodologist", "methodologist123")
        admin = _token(client, "admin", "admin123")
        methodologist_headers = {"Authorization": f"Bearer {methodologist}"}
        admin_headers = {"Authorization": f"Bearer {admin}"}

        created = client.post(
            "/v1/scenario-drafts",
            headers=methodologist_headers,
            json={
                "incident_description": "Потеря охлаждения вызывает рост давления колонны.",
                "difficulty": "junior",
                "source_refs": ["Утверждённый регламент 7.9"],
                "target_competencies": ["diagnostics", "safety"],
                "fault_count": 1,
            },
        )
        assert created.status_code == 201
        draft = created.json()
        assert draft["status"] == "review"
        assert draft["published_scenario"] is None

        self_review = client.post(
            f"/v1/scenario-drafts/{draft['id']}/review",
            headers=methodologist_headers,
            json={"approve": True},
        )
        assert self_review.status_code == 409

        approved = client.post(
            f"/v1/scenario-drafts/{draft['id']}/review",
            headers=admin_headers,
            json={"approve": True},
        )
        assert approved.status_code == 200
        published = approved.json()["published_scenario"]
        assert approved.json()["status"] == "approved"
        assert published["id"].startswith("GEN-")

        scenarios = client.get("/v1/scenarios", headers=admin_headers).json()
        assert any(item["id"] == published["id"] for item in scenarios)


def test_rag_uses_only_independently_approved_documents() -> None:
    with TestClient(app) as client:
        methodologist = _token(client, "methodologist", "methodologist123")
        admin = _token(client, "admin", "admin123")
        methodologist_headers = {"Authorization": f"Bearer {methodologist}"}
        admin_headers = {"Authorization": f"Bearer {admin}"}

        created = client.post(
            "/v1/knowledge-documents",
            headers=methodologist_headers,
            json={
                "source_id": "regulation:test-pressure",
                "title": "Рост давления колонны",
                "text": (
                    "При росте давления учебная процедура требует проверить охлаждение "
                    "и подтвердить показания приборов."
                ),
            },
        )
        assert created.status_code == 201
        document = created.json()
        assert document["approved"] is False

        self_approval = client.post(
            f"/v1/knowledge-documents/{document['id']}/approve",
            headers=methodologist_headers,
        )
        assert self_approval.status_code == 409

        approved = client.post(
            f"/v1/knowledge-documents/{document['id']}/approve",
            headers=admin_headers,
        )
        assert approved.status_code == 200
        assert approved.json()["approved"] is True
