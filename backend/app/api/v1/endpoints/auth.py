"""
Authentication Endpoints.
User registration, login, token generation, and profile retrieval.
"""
from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.rate_limit import rate_limit
from app.core.security import get_password_hash, verify_password, create_access_token
from app.core.exceptions import AppException, AuthenticationException, ValidationException
from app.database.session import get_db
from app.models.user import User
from app.schemas.auth import UserRegisterRequest, UserLoginRequest, TokenResponse
from app.schemas.user import UserResponse
from app.api.deps import get_current_active_user

settings = get_settings()
router = APIRouter()

# Precomputed bcrypt hash used for constant-time dummy verification on unknown emails
_DUMMY_BCRYPT_HASH = get_password_hash("idp-constant-time-timing-guard-password-2026")


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register New User",
    description="Registers a new user account with hashed credentials and returns the created profile.",
    dependencies=[Depends(rate_limit(scope="auth_register", setting_attr="RATE_LIMIT_AUTH_PER_MINUTE", key_by="ip"))],
)
def register(
    payload: UserRegisterRequest,
    db: Session = Depends(get_db),
) -> User:
    """
    Registers a new user account after validating email uniqueness and password strength.
    """
    # Check for existing email
    existing_user = db.query(User).filter(User.email == payload.email).first()
    if existing_user:
        raise AppException(
            message="A user with this email address already exists.",
            status_code=status.HTTP_400_BAD_REQUEST,
            error_code="EMAIL_ALREADY_EXISTS",
            details={},
        )

    # Hash password securely
    hashed_password = get_password_hash(payload.password)

    new_user = User(
        email=payload.email,
        hashed_password=hashed_password,
        full_name=payload.full_name,
        is_active=True,
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)

    return new_user


@router.post(
    "/login",
    response_model=TokenResponse,
    status_code=status.HTTP_200_OK,
    summary="User Login",
    dependencies=[Depends(rate_limit(scope="auth_login", setting_attr="RATE_LIMIT_AUTH_PER_MINUTE", key_by="ip"))],
    description=(
        "Authenticates credentials and returns a signed JWT access token. "
        "Supports both JSON request bodies ({'email': '...', 'password': '...'}) "
        "and OAuth2 password form-data (username/password) for Swagger UI Authorize flow."
    ),
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/json": {
                    "schema": {
                        "type": "object",
                        "properties": {
                            "email": {
                                "type": "string",
                                "format": "email",
                                "example": "user@example.com",
                                "description": "User's registered email address",
                            },
                            "password": {
                                "type": "string",
                                "example": "SecurePassword123!",
                                "description": "Account password",
                            },
                        },
                        "required": ["email", "password"],
                    }
                },
                "application/x-www-form-urlencoded": {
                    "schema": {
                        "type": "object",
                        "properties": {
                            "username": {
                                "type": "string",
                                "example": "user@example.com",
                                "description": "User's registered email address",
                            },
                            "password": {
                                "type": "string",
                                "example": "SecurePassword123!",
                                "description": "Account password",
                            },
                            "grant_type": {
                                "type": "string",
                                "example": "password",
                                "description": "OAuth2 grant type",
                            },
                        },
                        "required": ["username", "password"],
                    }
                },
            },
        }
    },
)
async def login(
    request: Request,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """
    Authenticates user credentials and issues a JWT access token.
    Accepts credentials from either application/json or application/x-www-form-urlencoded.
    Uses generic error messages to prevent account enumeration.
    """
    content_type = request.headers.get("content-type", "")

    email = None
    password = None

    if "application/x-www-form-urlencoded" in content_type or "multipart/form-data" in content_type:
        form = await request.form()
        email = form.get("username") or form.get("email")
        password = form.get("password")
        if not email or not password:
            raise ValidationException(
                message="Both 'username' (email) and 'password' form fields are required.",
                details={"username": bool(email), "password": bool(password)},
            )
    else:
        try:
            body = await request.json()
        except Exception:
            raise ValidationException(
                message="Invalid JSON request body or missing Content-Type header.",
                details={},
            )
        if not isinstance(body, dict):
            raise ValidationException(
                message="Request body must be a valid JSON object.",
                details={},
            )
        email = body.get("email") or body.get("username")
        password = body.get("password")
        if not email or not password:
            missing_fields = []
            if not email:
                missing_fields.append("email")
            if not password:
                missing_fields.append("password")
            raise ValidationException(
                message=f"Missing required fields: {', '.join(missing_fields)}",
                details={"missing": missing_fields},
            )

    normalized_email = str(email).strip().lower()
    user = db.query(User).filter(User.email == normalized_email).first()

    # Verify user and password hash in constant time (including dummy hash when user absent)
    candidate_hash = user.hashed_password if user else _DUMMY_BCRYPT_HASH
    password_ok = verify_password(str(password), candidate_hash)
    if not user or not password_ok:
        raise AuthenticationException(
            message="Invalid email or password",
            details={},
        )

    # Ensure account is active
    if not user.is_active:
        raise AuthenticationException(
            message="User account is deactivated. Please contact support.",
            details={},
        )

    # Issue JWT access token
    access_token = create_access_token(
        subject=str(user.id),
        claims={"email": user.email},
    )

    return TokenResponse(
        access_token=access_token,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


@router.get(
    "/me",
    response_model=UserResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Authenticated User Profile",
    description="Returns the profile information of the currently authenticated user.",
)
def get_me(
    current_user: User = Depends(get_current_active_user),
) -> User:
    """
    Returns the authenticated user's safe profile.
    """
    return current_user
