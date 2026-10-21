from datetime import timedelta

import jwt

from app.core import security
from app.core.config import settings


def test_hash_and_verify_password():
    hashed = security.hash_password("secret123")
    assert hashed != "secret123"
    assert security.verify_password("secret123", hashed)
    assert not security.verify_password("wrong", hashed)


def test_create_and_decode_token():
    token = security.create_access_token(subject="42")
    payload = security.decode_token(token)
    assert payload["sub"] == "42"


def test_token_expiry():
    token = security.create_access_token(subject="1", expires_delta=timedelta(seconds=-1))
    try:
        security.decode_token(token)
    except jwt.PyJWTError:
        pass
    else:
        raise AssertionError("Expired token should not decode")


def test_token_signed_with_configured_secret():
    token = security.create_access_token(subject="7")
    decoded = jwt.decode(token, settings.secret_key, algorithms=[settings.algorithm])
    assert decoded["sub"] == "7"


import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_settings_fails_when_secret_key_missing(monkeypatch):
    monkeypatch.delenv("SECRET_KEY", raising=False)
    with pytest.raises(ValidationError) as exc_info:
        Settings(_env_file=None, database_url="sqlite://")
    errors = exc_info.value.errors()
    assert any(err["loc"] == ("secret_key",) for err in errors)


def test_settings_fails_when_secret_key_is_blank(monkeypatch):
    monkeypatch.delenv("SECRET_KEY", raising=False)
    with pytest.raises(ValidationError) as exc_info:
        Settings(_env_file=None, secret_key="   ", database_url="sqlite://")
    errors = exc_info.value.errors()
    assert any(err["loc"] == ("secret_key",) and "non-empty" in str(err["msg"]) for err in errors)


def test_settings_fails_when_secret_key_is_too_short(monkeypatch):
    monkeypatch.delenv("SECRET_KEY", raising=False)
    with pytest.raises(ValidationError) as exc_info:
        Settings(_env_file=None, secret_key="short-key-1234", database_url="sqlite://")
    errors = exc_info.value.errors()
    assert any(
        err["loc"] == ("secret_key",) and "at least 32 characters" in str(err["msg"])
        for err in errors
    )


def test_settings_fails_when_secret_key_is_placeholder(monkeypatch):
    monkeypatch.delenv("SECRET_KEY", raising=False)
    with pytest.raises(ValidationError) as exc_info:
        Settings(
            _env_file=None,
            secret_key="replace-with-a-long-random-secret-key",
            database_url="sqlite://",
        )
    errors = exc_info.value.errors()
    assert any(
        err["loc"] == ("secret_key",) and "replace-" in str(err["msg"])
        for err in errors
    )


def test_settings_fails_when_database_url_missing(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValidationError) as exc_info:
        Settings(_env_file=None, secret_key="test-dummy-key-with-sufficient-length-32-chars")
    errors = exc_info.value.errors()
    assert any(err["loc"] == ("database_url",) for err in errors)


def test_settings_fails_when_database_url_is_blank(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValidationError) as exc_info:
        Settings(
            _env_file=None,
            database_url="   ",
            secret_key="test-dummy-key-with-sufficient-length-32-chars",
        )
    errors = exc_info.value.errors()
    assert any(err["loc"] == ("database_url",) and "non-empty" in str(err["msg"]) for err in errors)
