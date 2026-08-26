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
