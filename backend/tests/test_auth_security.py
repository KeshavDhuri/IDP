"""
Phase 17.2 & 17.10 Security Tests:
- Config / Production secret & algorithm validation
- JWT type claim & error non-disclosure
- HTTP security headers & X-Request-ID sanitization
- Process-local sliding-window rate limiting
- Non-secret readiness telemetry on /health & /status
"""
from __future__ import annotations

from datetime import timedelta
import uuid

import pytest
from fastapi.testclient import TestClient
from jose import jwt

from app.core.config import Settings, get_settings
from app.core.rate_limit import rate_limiter
from app.core.security import create_access_token, decode_access_token
from app.core.exceptions import AuthenticationException
from app.main import app


client = TestClient(app)


def test_production_settings_reject_insecure_secrets_and_configs():
    # Default key rejected in production
    with pytest.raises(ValueError, match="SECRET_KEY"):
        Settings(
            APP_ENV="production",
            DEBUG=False,
            SECRET_KEY="development-insecure-secret-key-idp-2026-secure-32chars",
            CORS_ORIGINS=["https://app.example.com"],
        )

    # Short key rejected in production
    with pytest.raises(ValueError, match="SECRET_KEY"):
        Settings(
            APP_ENV="production",
            DEBUG=False,
            SECRET_KEY="too-short-secret",
            CORS_ORIGINS=["https://app.example.com"],
        )

    # DEBUG=True rejected in production
    with pytest.raises(ValueError, match="DEBUG"):
        Settings(
            APP_ENV="production",
            DEBUG=True,
            SECRET_KEY="A9!xK2#pQ8$mL4@vZ7&nR1*wT5^yB3%cD6+jH0=fS",
            CORS_ORIGINS=["https://app.example.com"],
        )

    # Wildcard CORS rejected in production
    with pytest.raises(ValueError, match="CORS_ORIGINS"):
        Settings(
            APP_ENV="production",
            DEBUG=False,
            SECRET_KEY="A9!xK2#pQ8$mL4@vZ7&nR1*wT5^yB3%cD6+jH0=fS",
            CORS_ORIGINS=["*"],
        )

    # Unsupported JWT algorithm rejected
    with pytest.raises(ValueError, match="JWT signing algorithm"):
        Settings(ALGORITHM="none")

    # Valid production config succeeds
    prod = Settings(
        APP_ENV="production",
        DEBUG=False,
        SECRET_KEY="A9!xK2#pQ8$mL4@vZ7&nR1*wT5^yB3%cD6+jH0=fS",
        CORS_ORIGINS=["https://app.example.com"],
    )
    assert prod.APP_ENV == "production"
    assert prod.ALGORITHM == "HS256"


def test_jwt_requires_access_token_type_and_valid_claims():
    cfg = get_settings()
    # Non-access token type rejected even with valid signature
    refresh_like = jwt.encode(
        {"sub": "1", "exp": 9999999999, "type": "refresh_token"},
        cfg.SECRET_KEY,
        algorithm=cfg.ALGORITHM,
    )
    with pytest.raises(AuthenticationException):
        decode_access_token(refresh_like)

    # Valid access token accepted
    good = create_access_token("42", expires_delta=timedelta(minutes=5))
    decoded = decode_access_token(good)
    assert decoded["sub"] == "42"
    assert decoded["type"] == "access_token"


def test_auth_errors_do_not_disclose_email_or_user_id():
    rate_limiter.reset()
    unique_email = f"sec_{uuid.uuid4().hex[:8]}@example.com"
    r1 = client.post(
        "/api/v1/auth/register",
        json={"email": unique_email, "password": "StrongPassword123!", "full_name": "Sec User"},
    )
    assert r1.status_code == 201

    # Duplicate registration should not echo email in error.details
    r_dup = client.post(
        "/api/v1/auth/register",
        json={"email": unique_email, "password": "StrongPassword123!", "full_name": "Sec User"},
    )
    assert r_dup.status_code == 400
    assert "email" not in r_dup.json()["error"]["details"]

    # Token pointing to nonexistent user_id must not leak user_id
    ghost_token = create_access_token("999999999")
    r_ghost = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {ghost_token}"})
    assert r_ghost.status_code == 401
    assert "user_id" not in r_ghost.json()["error"]["details"]


def test_security_headers_and_request_id_sanitization():
    # Valid safe request ID is echoed
    r_good = client.get("/health", headers={"X-Request-ID": "req-phase17-check_01"})
    assert r_good.status_code == 200
    assert r_good.headers["X-Request-ID"] == "req-phase17-check_01"
    assert r_good.headers["X-Content-Type-Options"] == "nosniff"
    assert r_good.headers["X-Frame-Options"] == "DENY"
    assert r_good.headers["Referrer-Policy"] == "no-referrer"
    assert "camera=()" in r_good.headers["Permissions-Policy"]

    # Unsafe X-Request-ID with header injection / special chars is replaced
    r_bad = client.get("/health", headers={"X-Request-ID": "bad id; rm -rf /"})
    assert r_bad.status_code == 200
    assert r_bad.headers["X-Request-ID"] != "bad id; rm -rf /"

    # /api/ responses enforce Cache-Control: no-store
    r_api = client.get("/api/v1/system/health")
    assert r_api.status_code == 200
    assert r_api.headers.get("Cache-Control") == "no-store"
    assert "ocr_available" in r_api.json()
    assert "ai_enabled" in r_api.json()


def test_rate_limiter_enforces_429_and_retry_after(monkeypatch):
    rate_limiter.reset()
    cfg = get_settings()
    monkeypatch.setattr(cfg, "RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(cfg, "RATE_LIMIT_AUTH_PER_MINUTE", 3)

    try:
        for idx in range(3):
            res = client.post(
                "/api/v1/auth/login",
                json={"email": f"missing_{idx}@example.com", "password": "WrongPassword123!"},
            )
            assert res.status_code == 401

        blocked = client.post(
            "/api/v1/auth/login",
            json={"email": "missing_4@example.com", "password": "WrongPassword123!"},
        )
        assert blocked.status_code == 429
        assert "Retry-After" in blocked.headers
        assert blocked.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"
    finally:
        rate_limiter.reset()
