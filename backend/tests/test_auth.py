"""
Comprehensive Unit and Integration Tests for Authentication and User Management.
Tests registration, login, bcrypt hashing, JWT issuance, token verification, and protected routes.
"""
from datetime import timedelta
import uuid
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.main import app
from app.database.session import SessionLocal
from app.models.user import User
from app.core.security import get_password_hash, create_access_token

client = TestClient(app)


@pytest.fixture(scope="function")
def db():
    """Provides an isolated database session for testing."""
    session: Session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


def test_successful_user_registration(db: Session):
    """1. Test that a new user can register successfully with valid credentials."""
    email = f"new_user_{uuid.uuid4().hex[:8]}@example.com"
    payload = {
        "email": email,
        "password": "SecurePassword2026!",
        "full_name": "New Registered User",
    }
    response = client.post("/api/v1/auth/register", json=payload)
    assert response.status_code == 201
    data = response.json()
    assert data["email"] == email.lower()
    assert data["full_name"] == "New Registered User"
    assert data["is_active"] is True
    assert "id" in data
    assert "hashed_password" not in data
    assert "password" not in data

    # Cleanup
    db.query(User).filter_by(email=email.lower()).delete()
    db.commit()


def test_registration_invalid_email():
    """2. Test that registration rejects invalid email format."""
    payload = {
        "email": "not-a-valid-email-address",
        "password": "ValidPassword123!",
        "full_name": "Invalid Email User",
    }
    response = client.post("/api/v1/auth/register", json=payload)
    assert response.status_code == 422
    data = response.json()
    assert data["success"] is False
    assert data["error"]["code"] == "REQUEST_VALIDATION_ERROR"


def test_registration_short_password():
    """3. Test that registration rejects weak/short passwords (< 8 characters)."""
    payload = {
        "email": f"short_pwd_{uuid.uuid4().hex[:8]}@example.com",
        "password": "short",
        "full_name": "Short Password User",
    }
    response = client.post("/api/v1/auth/register", json=payload)
    assert response.status_code == 422
    data = response.json()
    assert data["success"] is False
    assert data["error"]["code"] == "REQUEST_VALIDATION_ERROR"


def test_registration_duplicate_email(db: Session):
    """4. Test that registration rejects duplicate email addresses."""
    email = f"dup_{uuid.uuid4().hex[:8]}@example.com"
    user = User(
        email=email,
        hashed_password=get_password_hash("ValidPassword123!"),
        full_name="Original User",
    )
    db.add(user)
    db.commit()

    payload = {
        "email": email,
        "password": "AnotherPassword123!",
        "full_name": "Duplicate User",
    }
    response = client.post("/api/v1/auth/register", json=payload)
    assert response.status_code == 400
    data = response.json()
    assert data["success"] is False
    assert data["error"]["code"] == "EMAIL_ALREADY_EXISTS"

    # Cleanup
    db.query(User).filter_by(email=email).delete()
    db.commit()


def test_password_is_hashed_in_database(db: Session):
    """5. Test that the password stored in MySQL is a bcrypt hash and never plaintext."""
    email = f"hash_check_{uuid.uuid4().hex[:8]}@example.com"
    raw_password = "SecretPasswordToHash123!"
    payload = {
        "email": email,
        "password": raw_password,
        "full_name": "Hash Verification User",
    }
    response = client.post("/api/v1/auth/register", json=payload)
    assert response.status_code == 201

    stored_user = db.query(User).filter_by(email=email).first()
    assert stored_user is not None
    assert stored_user.hashed_password != raw_password
    assert stored_user.hashed_password.startswith("$2b$") or stored_user.hashed_password.startswith("$2a$")
    assert len(stored_user.hashed_password) >= 50

    # Cleanup
    db.delete(stored_user)
    db.commit()


def test_successful_login(db: Session):
    """6. Test that a registered user can log in and receive a valid JWT access token."""
    email = f"login_test_{uuid.uuid4().hex[:8]}@example.com"
    password = "CorrectLoginPassword123!"
    user = User(
        email=email,
        hashed_password=get_password_hash(password),
        full_name="Login Success User",
        is_active=True,
    )
    db.add(user)
    db.commit()

    login_payload = {
        "email": email,
        "password": password,
    }
    response = client.post("/api/v1/auth/login", json=login_payload)
    assert response.status_code == 200
    data = response.json()
    assert "access_token" in data
    assert data["token_type"] == "bearer"
    assert data["expires_in"] > 0

    # Cleanup
    db.delete(user)
    db.commit()


def test_login_incorrect_password(db: Session):
    """7. Test that login fails with generic error when submitting an incorrect password."""
    email = f"wrong_pwd_{uuid.uuid4().hex[:8]}@example.com"
    user = User(
        email=email,
        hashed_password=get_password_hash("ActualPassword123!"),
        full_name="Wrong Pwd User",
    )
    db.add(user)
    db.commit()

    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "WrongPasswordAttempt!"},
    )
    assert response.status_code == 401
    data = response.json()
    assert data["success"] is False
    assert data["error"]["code"] == "UNAUTHORIZED"
    assert "Invalid email or password" in data["error"]["message"]

    # Cleanup
    db.delete(user)
    db.commit()


def test_login_nonexistent_user():
    """8. Test that login fails with identical generic error for nonexistent emails."""
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "nonexistent_email_12345@example.com", "password": "SomePassword123!"},
    )
    assert response.status_code == 401
    data = response.json()
    assert data["success"] is False
    assert data["error"]["code"] == "UNAUTHORIZED"
    assert "Invalid email or password" in data["error"]["message"]


def test_login_inactive_user(db: Session):
    """9. Test that deactivated users cannot log in."""
    email = f"inactive_{uuid.uuid4().hex[:8]}@example.com"
    password = "InactivePassword123!"
    user = User(
        email=email,
        hashed_password=get_password_hash(password),
        full_name="Deactivated User",
        is_active=False,
    )
    db.add(user)
    db.commit()

    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert response.status_code == 401
    data = response.json()
    assert data["success"] is False
    assert "deactivated" in data["error"]["message"].lower()

    # Cleanup
    db.delete(user)
    db.commit()


def test_protected_me_endpoint_with_valid_jwt(db: Session):
    """10 & 14. Test that GET /me returns the current user profile when given a valid Bearer token."""
    email = f"me_test_{uuid.uuid4().hex[:8]}@example.com"
    user = User(
        email=email,
        hashed_password=get_password_hash("ValidPassword123!"),
        full_name="Profile Owner",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    token = create_access_token(subject=str(user.id), claims={"email": user.email})

    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["id"] == user.id
    assert data["email"] == email
    assert data["full_name"] == "Profile Owner"
    assert data["is_active"] is True
    assert "hashed_password" not in data

    # Cleanup
    db.delete(user)
    db.commit()


def test_protected_me_missing_authorization_header():
    """13. Test that GET /me rejects requests missing the Authorization header."""
    response = client.get("/api/v1/auth/me")
    assert response.status_code == 401
    data = response.json()
    assert data["success"] is False
    assert data["error"]["code"] == "UNAUTHORIZED"


def test_protected_me_invalid_token():
    """11. Test that GET /me rejects requests with a malformed/tampered JWT."""
    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer completely.invalid.tampered.token"},
    )
    assert response.status_code == 401
    data = response.json()
    assert data["success"] is False
    assert data["error"]["code"] == "UNAUTHORIZED"


def test_protected_me_expired_token(db: Session):
    """12. Test that GET /me rejects requests with an expired JWT."""
    email = f"expired_token_{uuid.uuid4().hex[:8]}@example.com"
    user = User(
        email=email,
        hashed_password=get_password_hash("ValidPassword123!"),
        full_name="Expired Token User",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    # Issue token with negative expiration (already expired)
    expired_token = create_access_token(
        subject=str(user.id),
        expires_delta=timedelta(minutes=-10),
    )

    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {expired_token}"},
    )
    assert response.status_code == 401
    data = response.json()
    assert data["success"] is False
    assert "expired" in data["error"]["message"].lower()

    # Cleanup
    db.delete(user)
    db.commit()


def test_protected_me_inactive_user(db: Session):
    """14b. Test that GET /me rejects requests even with a valid signature if user was deactivated."""
    email = f"deactivated_me_{uuid.uuid4().hex[:8]}@example.com"
    user = User(
        email=email,
        hashed_password=get_password_hash("ValidPassword123!"),
        full_name="Deactivated Profile User",
        is_active=False,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    token = create_access_token(subject=str(user.id), claims={"email": user.email})

    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 401
    data = response.json()
    assert data["success"] is False
    assert "deactivated" in data["error"]["message"].lower()

    # Cleanup
    db.delete(user)
    db.commit()


def test_response_models_never_expose_password_hashes():
    """15. Strict security test: ensure hashed_password field is absent from response models."""
    from app.schemas.user import UserResponse
    fields = UserResponse.model_fields.keys()
    assert "hashed_password" not in fields
    assert "password" not in fields
    assert "secret" not in fields


# ==============================================================================
# OAuth2 Form-Data (Swagger UI Authorize Flow) Compatibility Tests
# ==============================================================================

def test_swagger_oauth2_form_login_success(db: Session):
    """16. Test that Swagger Authorize OAuth2 form login (x-www-form-urlencoded) succeeds."""
    email = f"swagger_user_{uuid.uuid4().hex[:8]}@example.com"
    password = "SwaggerPassword2026!"
    user = User(
        email=email,
        hashed_password=get_password_hash(password),
        full_name="Swagger Flow User",
        is_active=True,
    )
    db.add(user)
    db.commit()

    # Swagger UI Authorize sends application/x-www-form-urlencoded with username and password
    form_data = {
        "username": email,
        "password": password,
        "grant_type": "password",
    }
    response = client.post("/api/v1/auth/login", data=form_data)
    assert response.status_code == 200
    data = response.json()
    assert "access_token" in data
    assert data["token_type"] == "bearer"
    assert data["expires_in"] > 0

    # Verify that the token generated from the form flow works on /me
    token = data["access_token"]
    me_resp = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me_resp.status_code == 200
    me_data = me_resp.json()
    assert me_data["email"] == email
    assert me_data["full_name"] == "Swagger Flow User"
    assert "hashed_password" not in me_data

    # Cleanup
    db.delete(user)
    db.commit()


def test_swagger_oauth2_form_login_incorrect_password(db: Session):
    """17. Test that OAuth2 form login fails on incorrect password with generic 401."""
    email = f"swagger_bad_pwd_{uuid.uuid4().hex[:8]}@example.com"
    user = User(
        email=email,
        hashed_password=get_password_hash("CorrectPassword123!"),
        full_name="Swagger User",
    )
    db.add(user)
    db.commit()

    response = client.post(
        "/api/v1/auth/login",
        data={"username": email, "password": "WrongPassword!"},
    )
    assert response.status_code == 401
    data = response.json()
    assert data["success"] is False
    assert data["error"]["code"] == "UNAUTHORIZED"
    assert "Invalid email or password" in data["error"]["message"]

    # Cleanup
    db.delete(user)
    db.commit()


def test_swagger_oauth2_form_login_nonexistent_user():
    """18. Test that OAuth2 form login fails on nonexistent user with generic 401."""
    response = client.post(
        "/api/v1/auth/login",
        data={"username": "nonexistent_form_user@example.com", "password": "Password123!"},
    )
    assert response.status_code == 401
    data = response.json()
    assert data["success"] is False
    assert data["error"]["code"] == "UNAUTHORIZED"
    assert "Invalid email or password" in data["error"]["message"]


def test_swagger_oauth2_form_login_inactive_user(db: Session):
    """19. Test that OAuth2 form login rejects deactivated users."""
    email = f"swagger_inactive_{uuid.uuid4().hex[:8]}@example.com"
    password = "InactivePassword123!"
    user = User(
        email=email,
        hashed_password=get_password_hash(password),
        full_name="Swagger Inactive User",
        is_active=False,
    )
    db.add(user)
    db.commit()

    response = client.post(
        "/api/v1/auth/login",
        data={"username": email, "password": password},
    )
    assert response.status_code == 401
    data = response.json()
    assert data["success"] is False
    assert "deactivated" in data["error"]["message"].lower()

    # Cleanup
    db.delete(user)
    db.commit()


def test_swagger_oauth2_form_login_missing_fields():
    """20. Test that OAuth2 form login rejects missing required fields with 422."""
    response = client.post(
        "/api/v1/auth/login",
        data={"username": "missing_password@example.com"},
    )
    assert response.status_code == 422
    data = response.json()
    assert data["success"] is False
    assert data["error"]["code"] == "VALIDATION_ERROR"
