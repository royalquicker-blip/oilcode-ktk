#!/usr/bin/env python3
"""Generate a scrypt hash for BOOTSTRAP_USERS_JSON without echoing the password."""

from getpass import getpass

from oilcode.auth import hash_password, validate_password_strength


if __name__ == "__main__":
    password = getpass("Password: ")
    confirmation = getpass("Repeat password: ")
    if password != confirmation:
        raise SystemExit("passwords do not match")
    try:
        validate_password_strength(password)
    except ValueError as exc:
        raise SystemExit(f"password does not meet policy: {exc}") from exc
    print(hash_password(password))
