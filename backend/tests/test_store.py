from datetime import UTC, datetime, timedelta

import pytest

from oilcode.domain import SecurityEvent, StoredUserAccount
from oilcode.store import MemoryStore


@pytest.mark.asyncio
async def test_login_lockout_after_max_attempts() -> None:
    store = MemoryStore()

    assert await store.is_login_locked("operator") is False
    for _ in range(4):
        await store.register_failed_login("operator", max_attempts=5, lockout_s=60)
        assert await store.is_login_locked("operator") is False
    await store.register_failed_login("operator", max_attempts=5, lockout_s=60)

    assert await store.is_login_locked("operator") is True


@pytest.mark.asyncio
async def test_clear_failed_logins_removes_lock() -> None:
    store = MemoryStore()
    for _ in range(5):
        await store.register_failed_login("operator", max_attempts=5, lockout_s=60)
    assert await store.is_login_locked("operator") is True

    await store.clear_failed_logins("operator")

    assert await store.is_login_locked("operator") is False


@pytest.mark.asyncio
async def test_update_password_replaces_hash_and_flag() -> None:
    store = MemoryStore()
    await store.create_user(
        StoredUserAccount(
            username="operator",
            full_name="Operator",
            password_hash="scrypt$old",
            roles=["operator"],
            must_change_password=True,
        )
    )

    await store.update_password("operator", "scrypt$new", False)

    updated = await store.get_user("operator")
    assert updated is not None
    assert updated.password_hash == "scrypt$new"
    assert updated.must_change_password is False


@pytest.mark.asyncio
async def test_security_events_are_recorded_newest_first() -> None:
    store = MemoryStore()
    now = datetime.now(UTC)
    await store.record_security_event(
        SecurityEvent(
            host="test-host", event_type="login", subject="a", result="success", occurred_at=now
        )
    )
    await store.record_security_event(
        SecurityEvent(
            host="test-host",
            event_type="login",
            subject="b",
            result="failure",
            occurred_at=now + timedelta(seconds=1),
        )
    )

    events = await store.list_security_events()

    assert [event.subject for event in events] == ["b", "a"]
