
from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path, PureWindowsPath
import hashlib
import hmac
import json
import secrets
import uuid
import re
import time

import pandas as pd
from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import __version__
from .ai import ai_status
from .agent import run_financial_agent
from .config import (
    APP_ENV,
    APP_NAME,
    BOOTSTRAP_SECRET,
    CORS_ORIGINS,
    MAX_UPLOAD_MB,
    UPLOAD_DIR,
    JWT_SECRET,
    MODEL_STORE_DIR,
)
from .database import Base, SessionLocal, engine, get_db, migrate_recovery_email_schema
from .documents import ingest_document, list_documents, search_documents
from .finance import (
    detect_anomalies,
    detect_ml_anomalies,
    parse_financial_upload,
    records_dataframe,
    replace_financial_records,
    summary,
    variance_table,
)
from .forecasting import (
    aggregate_periods,
    forecast_series,
    scenario_analysis,
    train_forecast_model,
)
from .models import (
    AdvancedMLRun,
    AuditLog,
    AuthSession,
    Document,
    EmailRecoveryProof,
    FinancialRecord,
    MLRun,
    Organization,
    OTPChallenge,
    User,
)
from .reports import build_report
from .schemas import (
    BootstrapRequest,
    ChatRequest,
    EmailRecoveryRequest,
    EmailRecoveryRevealRequest,
    LoginRequest,
    OTPResendRequest,
    OTPVerifyRequest,
    PasswordRecoveryRequest,
    PasswordResetRequest,
    PasswordChange,
    RecoveryEmailChangeRequest,
    RegisterRequest,
    ScenarioRequest,
    SentimentRequest,
    UserCreate,
    UserUpdate,
)
from .ml.capabilities import get_capabilities
from .ml.drift import detect_drift
from .ml.financial_transformer import (
    analyze_financial_sentiment,
    forecast_saved_transformer,
)
from .ml.hybrid_rag import hybrid_search_documents
from .ml.scheduler import (
    scheduler_status,
    start_retraining_scheduler,
    stop_retraining_scheduler,
)
from .ml.service import (
    activate_committed_promotion,
    run_advanced_training,
    serialize_advanced_run,
)
from .security import (
    create_access_token,
    decode_access_token,
    hash_password,
    validate_password,
    verify_password,
)
from .email_otp import EmailDeliveryError, send_otp_email, send_security_notification


@asynccontextmanager
async def lifespan(_app: FastAPI):
    migrate_recovery_email_schema(engine)
    Base.metadata.create_all(bind=engine)

    with SessionLocal() as db:
        bootstrap_workspace(db)

    start_retraining_scheduler()

    try:
        yield
    finally:
        stop_retraining_scheduler()


app = FastAPI(
    title=f"{APP_NAME} API",
    version=__version__,
    description=(
        "Local-first financial planning, role-based workspace access "
        "and explainable analytics."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

security_scheme = HTTPBearer(auto_error=False)
_login_attempts: dict[str, list[float]] = {}
_recovery_attempts: dict[str, list[float]] = {}


def get_default_organization(db: Session) -> Organization:
    organization = db.scalar(
        select(Organization).where(Organization.slug == "default")
    )

    if organization is None:
        organization = Organization(
            name="FinSight Demo Workspace",
            slug="default",
        )
        db.add(organization)
        db.flush()

    return organization


def add_audit(
    db: Session,
    user: User | None,
    action: str,
    target_type: str,
    target_id: str | None = None,
    detail: str = "",
) -> None:
    if user is not None:
        db.add(
            AuditLog(
                organization_id=user.organization_id,
                actor_user_id=user.id,
                action=action,
                target_type=target_type,
                target_id=target_id,
                detail=detail[:1000],
            )
        )


def bootstrap_workspace(db: Session) -> None:
    organization = get_default_organization(db)

    count = (
        db.scalar(
            select(func.count(FinancialRecord.id)).where(
                FinancialRecord.organization_id == organization.id
            )
        )
        or 0
    )

    if count == 0:
        sample_path = (
            Path(__file__).resolve().parents[1]
            / "data"
            / "demo_financials.csv"
        )

        if sample_path.exists():
            frame = pd.read_csv(sample_path)
        else:
            frame = pd.DataFrame(
                [
                    {
                        "department": "Marketing",
                        "category": "Campaigns",
                        "period": "Q1",
                        "budget": 50000,
                        "actual": 57500,
                    },
                    {
                        "department": "Engineering",
                        "category": "Cloud",
                        "period": "Q1",
                        "budget": 80000,
                        "actual": 76000,
                    },
                ]
            )

        replace_financial_records(db, organization.id, frame)

    db.commit()


@app.get("/health")
def health(db: Session = Depends(get_db)):
    try:
        db.execute(select(1))
        return {
            "status": "ok",
            "service": "finsight-api",
            "version": __version__,
            "database": "ok",
        }
    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Database is unavailable.",
        )


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(
        security_scheme
    ),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None:
        raise HTTPException(
            status_code=401,
            detail="Sign in to continue.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        user_id, token_id = decode_access_token(
            credentials.credentials
        )
    except ValueError:
        raise HTTPException(
            status_code=401,
            detail="Your session is invalid or has expired. Sign in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    session = db.get(AuthSession, token_id)

    if (
        session is None
        or session.user_id != user_id
        or session.revoked_at is not None
    ):
        raise HTTPException(
            status_code=401,
            detail="This session has been signed out. Please sign in again.",
        )

    user = db.get(User, user_id)

    if user is None or not user.is_active:
        raise HTTPException(
            status_code=401,
            detail="This account is unavailable. Contact your administrator.",
        )

    return user


def require_admin(
    user: User = Depends(get_current_user),
) -> User:
    if user.role != "admin":
        raise HTTPException(
            status_code=403,
            detail="Administrator access is required.",
        )

    return user


def user_payload(user: User) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role,
        "is_active": user.is_active,
        "all_features_access": True,
        "created_at": (
            user.created_at.isoformat()
            if user.created_at
            else None
        ),
    }


def issue_access_token(
    db: Session,
    user: User,
) -> tuple[str, datetime]:
    token, expires, token_id = create_access_token(user.id)

    db.add(
        AuthSession(
            id=token_id,
            user_id=user.id,
            expires_at=expires,
        )
    )

    return token, expires


def revoke_user_sessions(
    db: Session,
    user_id: int,
) -> int:
    sessions = db.scalars(
        select(AuthSession).where(
            AuthSession.user_id == user_id,
            AuthSession.revoked_at.is_(None),
        )
    ).all()

    now = datetime.now(timezone.utc)

    for session in sessions:
        session.revoked_at = now

    return len(sessions)


def validate_email(email: str) -> str:
    normalized = email.strip().lower()

    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", normalized):
        raise HTTPException(
            status_code=422,
            detail="Enter a valid email address.",
        )

    return normalized


@app.get("/api/auth/bootstrap-status")
def bootstrap_status(db: Session = Depends(get_db)):
    org = get_default_organization(db)

    count = (
        db.scalar(
            select(func.count(User.id)).where(
                User.organization_id == org.id
            )
        )
        or 0
    )

    return {
        "needs_admin_setup": count == 0,
        "workspace": org.name,
    }


@app.post("/api/auth/bootstrap")
def bootstrap_admin(
    payload: BootstrapRequest,
    db: Session = Depends(get_db),
):
    if APP_ENV == "production" and not hmac.compare_digest(
        payload.bootstrap_secret,
        BOOTSTRAP_SECRET,
    ):
        raise HTTPException(
            status_code=403,
            detail="A valid one-time workspace setup key is required.",
        )

    if engine.dialect.name == "sqlite":
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")

    org = get_default_organization(db)

    count = (
        db.scalar(
            select(func.count(User.id)).where(
                User.organization_id == org.id
            )
        )
        or 0
    )

    if count:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Initial administrator setup has already been completed.",
        )

    email = validate_email(payload.email)

    try:
        password_hash = hash_password(payload.password)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        )

    user = User(
        organization_id=org.id,
        email=email,
        full_name=payload.full_name.strip(),
        password_hash=password_hash,
        role="admin",
        is_active=True,
    )

    db.add(user)

    try:
        db.flush()

        add_audit(
            db,
            user,
            "workspace.bootstrapped",
            "user",
            str(user.id),
            "Initial administrator created.",
        )

        token, expires = issue_access_token(db, user)

        db.commit()
        db.refresh(user)

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="An account with this email already exists.",
        )

    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_at": expires.isoformat(),
        "user": user_payload(user),
    }


# ============================================================
# EMAIL OTP AUTHENTICATION
# ============================================================

def _otp_digest(challenge_id: str, code: str) -> str:
    return hmac.new(
        JWT_SECRET.encode("utf-8"),
        f"{challenge_id}:{code}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)

    return value.astimezone(timezone.utc)


def _issue_otp(
    db: Session,
    email: str,
    purpose: str,
    *,
    full_name: str | None = None,
    password_hash: str | None = None,
    user_id: int | None = None,
) -> dict:
    now = datetime.now(timezone.utc)

    previous_query = select(OTPChallenge).where(
        OTPChallenge.email == email,
        OTPChallenge.purpose == purpose,
        OTPChallenge.consumed_at.is_(None),
    )
    if user_id is None:
        previous_query = previous_query.where(OTPChallenge.user_id.is_(None))
    else:
        previous_query = previous_query.where(OTPChallenge.user_id == user_id)
    previous = db.scalars(previous_query).all()

    if any(
        (now - _utc(item.last_sent_at)).total_seconds() < 60
        for item in previous
    ):
        raise HTTPException(
            status_code=429,
            detail="Please wait 60 seconds before requesting another code.",
        )

    challenge_id = uuid.uuid4().hex
    code = f"{secrets.randbelow(1_000_000):06d}"

    challenge = OTPChallenge(
        id=challenge_id,
        email=email,
        purpose=purpose,
        full_name=full_name,
        password_hash=password_hash,
        user_id=user_id,
        code_hash=_otp_digest(challenge_id, code),
        attempts=0,
        expires_at=now + timedelta(minutes=5),
        created_at=now,
        last_sent_at=now,
    )

    try:
        # Send email before invalidating previous challenges.
        send_otp_email(email, code, purpose)

        for item in previous:
            item.consumed_at = now

        db.add(challenge)
        db.commit()

    except EmailDeliveryError as exc:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail=str(exc),
        )

    except Exception:
        db.rollback()
        raise

    return {
        "message": "A verification code has been sent to your email address.",
        "challenge_id": challenge_id,
        "expires_in_seconds": 300,
        "resend_after_seconds": 60,
    }


def _consume_otp(
    db: Session,
    challenge_id: str,
    code: str,
    expected_purposes: set[str],
) -> tuple[OTPChallenge, datetime]:
    challenge = db.get(OTPChallenge, challenge_id)
    now = datetime.now(timezone.utc)

    if (
        challenge is None
        or challenge.consumed_at is not None
        or challenge.purpose not in expected_purposes
    ):
        raise HTTPException(
            status_code=400,
            detail="This verification request is invalid. Start again.",
        )

    if _utc(challenge.expires_at) <= now:
        challenge.consumed_at = now
        db.commit()
        raise HTTPException(
            status_code=400,
            detail="This code has expired. Request a new one.",
        )

    if challenge.attempts >= 5:
        challenge.consumed_at = now
        db.commit()
        raise HTTPException(
            status_code=429,
            detail="Too many incorrect codes. Start again.",
        )

    if not hmac.compare_digest(
        challenge.code_hash,
        _otp_digest(challenge.id, code),
    ):
        challenge.attempts += 1
        if challenge.attempts >= 5:
            challenge.consumed_at = now
        db.commit()
        raise HTTPException(
            status_code=400,
            detail="The verification code is incorrect.",
        )

    challenge.consumed_at = now
    return challenge, now


def _mask_email(email: str) -> str:
    local, separator, domain = email.partition("@")
    if not separator:
        return "•••"
    visible = local[:1]
    return f"{visible}{'*' * min(max(len(local) - 1, 2), 5)}@{domain}"


def _limit_recovery_requests(request: Request) -> None:
    client_ip = request.client.host if request.client else "unknown"
    now = time.monotonic()
    attempts = [
        stamp
        for stamp in _recovery_attempts.get(client_ip, [])
        if now - stamp < 60
    ]
    if len(attempts) >= 10:
        raise HTTPException(
            status_code=429,
            detail="Too many recovery requests. Try again in one minute.",
        )
    attempts.append(now)
    _recovery_attempts[client_ip] = attempts


def _recovery_start_response(challenge_id: str | None = None) -> dict:
    return {
        "message": (
            "If the address is eligible, a verification code has been sent."
        ),
        "challenge_id": challenge_id or uuid.uuid4().hex,
        "expires_in_seconds": 300,
        "resend_after_seconds": 60,
    }


def _create_dummy_recovery_challenge(
    db: Session,
    email: str,
    purpose: str,
) -> str:
    now = datetime.now(timezone.utc)
    challenge_id = uuid.uuid4().hex
    code = f"{secrets.randbelow(1_000_000):06d}"
    db.add(
        OTPChallenge(
            id=challenge_id,
            email=email,
            purpose=purpose,
            user_id=None,
            code_hash=_otp_digest(challenge_id, code),
            attempts=0,
            expires_at=now + timedelta(minutes=5),
            created_at=now,
            last_sent_at=now,
        )
    )
    db.commit()
    return challenge_id


def _get_or_create_dummy_recovery_challenge(
    db: Session,
    email: str,
    purpose: str,
) -> str:
    now = datetime.now(timezone.utc)
    existing = db.scalar(
        select(OTPChallenge)
        .where(
            OTPChallenge.email == email,
            OTPChallenge.purpose == purpose,
            OTPChallenge.user_id.is_(None),
            OTPChallenge.consumed_at.is_(None),
        )
        .order_by(OTPChallenge.created_at.desc())
        .limit(1)
    )
    if (
        existing is not None
        and (now - _utc(existing.last_sent_at)).total_seconds() < 60
    ):
        return existing.id
    return _create_dummy_recovery_challenge(db, email, purpose)


def _start_recovery_otp(
    db: Session,
    email: str,
    purpose: str,
    request: Request,
    *,
    user_id: int | None = None,
) -> dict:
    _limit_recovery_requests(request)
    try:
        result = _issue_otp(
            db,
            email,
            purpose,
            user_id=user_id,
        )
    except HTTPException as exc:
        if exc.status_code == 429:
            if user_id is not None:
                active_id = db.scalar(
                    select(OTPChallenge.id)
                    .where(
                        OTPChallenge.email == email,
                        OTPChallenge.purpose == purpose,
                        OTPChallenge.user_id == user_id,
                        OTPChallenge.consumed_at.is_(None),
                    )
                    .order_by(OTPChallenge.created_at.desc())
                    .limit(1)
                )
                if active_id:
                    return _recovery_start_response(active_id)
            return _recovery_start_response(
                _get_or_create_dummy_recovery_challenge(db, email, purpose)
            )
        if exc.status_code == 503:
            raise HTTPException(
                status_code=503,
                detail="Recovery email delivery is temporarily unavailable. Try again later.",
            ) from exc
        raise
    return _recovery_start_response(result["challenge_id"])


@app.post("/api/auth/register", status_code=202)
def register(
    payload: RegisterRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    email = validate_email(payload.email)

    org = get_default_organization(db)

    if db.scalar(
        select(User.id).where(
            User.organization_id == org.id,
            User.email == email,
        )
    ):
        raise HTTPException(
            status_code=409,
            detail="An account with this email already exists.",
        )

    try:
        password_hash = hash_password(payload.password)
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        )

    return _issue_otp(
        db,
        email,
        "register",
        full_name=payload.full_name.strip(),
        password_hash=password_hash,
    )


@app.post("/api/auth/login", status_code=202)
def login(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    client_ip = (
        request.client.host
        if request.client
        else "unknown"
    )

    now = time.monotonic()

    attempts = [
        stamp
        for stamp in _login_attempts.get(client_ip, [])
        if now - stamp < 60
    ]

    if len(attempts) >= 10:
        raise HTTPException(
            status_code=429,
            detail="Too many sign-in attempts. Try again in one minute.",
        )

    attempts.append(now)
    _login_attempts[client_ip] = attempts

    org = get_default_organization(db)
    email = validate_email(payload.email)

    user = db.scalar(
        select(User).where(
            User.organization_id == org.id,
            User.email == email,
        )
    )

    if user is None or not verify_password(
        payload.password,
        user.password_hash,
    ):
        raise HTTPException(
            status_code=401,
            detail="Email or password is incorrect.",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=403,
            detail="This account is inactive. Contact your administrator.",
        )

    _login_attempts.pop(client_ip, None)

    return _issue_otp(
        db,
        email,
        "login",
        user_id=user.id,
    )


@app.post("/api/auth/otp/verify")
def verify_otp(
    payload: OTPVerifyRequest,
    db: Session = Depends(get_db),
):
    challenge, now = _consume_otp(
        db,
        payload.challenge_id,
        payload.code,
        {"register", "login"},
    )
    org = get_default_organization(db)

    if challenge.purpose == "register":

        if not challenge.full_name or not challenge.password_hash:
            db.commit()

            raise HTTPException(
                status_code=400,
                detail="Registration request is incomplete. Start again.",
            )

        existing_user = db.scalar(
            select(User.id).where(
                User.organization_id == org.id,
                User.email == challenge.email,
            )
        )

        if existing_user:
            db.commit()

            raise HTTPException(
                status_code=409,
                detail="An account with this email already exists.",
            )

        user = User(
            organization_id=org.id,
            email=challenge.email,
            full_name=challenge.full_name,
            password_hash=challenge.password_hash,
            role="user",
            is_active=True,
        )

        db.add(user)
        db.flush()

        add_audit(
            db,
            user,
            "account.registered",
            "user",
            str(user.id),
            "Email address verified during registration.",
        )

    elif challenge.purpose == "login":

        user = (
            db.get(User, challenge.user_id)
            if challenge.user_id
            else None
        )

        if (
            user is None
            or not user.is_active
            or user.email != challenge.email
        ):
            db.commit()

            raise HTTPException(
                status_code=401,
                detail="This account is unavailable. Sign in again.",
            )

        user.last_login_at = now

    else:
        db.commit()

        raise HTTPException(
            status_code=400,
            detail="Unknown verification request. Start again.",
        )

    token, expires = issue_access_token(db, user)

    db.commit()
    db.refresh(user)

    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_at": expires.isoformat(),
        "user": user_payload(user),
    }


@app.post("/api/auth/otp/resend")
def resend_otp(
    payload: OTPResendRequest,
    db: Session = Depends(get_db),
):
    challenge = db.get(
        OTPChallenge,
        payload.challenge_id,
    )

    now = datetime.now(timezone.utc)

    if (
        challenge is None
        or challenge.consumed_at is not None
        or _utc(challenge.expires_at) <= now
    ):
        raise HTTPException(
            status_code=400,
            detail="This verification request has expired. Start again.",
        )

    if (
        now - _utc(challenge.last_sent_at)
    ).total_seconds() < 60:
        raise HTTPException(
            status_code=429,
            detail="Please wait 60 seconds between code requests.",
        )

    if challenge.attempts >= 5:
        raise HTTPException(
            status_code=429,
            detail="Too many incorrect codes. Start again.",
        )

    code = f"{secrets.randbelow(1_000_000):06d}"
    is_recovery = challenge.purpose in {"password_reset", "forgot_email"}
    should_deliver = not is_recovery or challenge.user_id is not None
    if should_deliver:
        try:
            # Deliver the new code before modifying the existing challenge.
            send_otp_email(
                challenge.email,
                code,
                challenge.purpose,
            )
        except EmailDeliveryError as exc:
            db.rollback()
            raise HTTPException(
                status_code=503,
                detail=str(exc),
            ) from exc

    challenge.code_hash = _otp_digest(
        challenge.id,
        code,
    )

    challenge.attempts = 0
    challenge.last_sent_at = now
    challenge.expires_at = now + timedelta(minutes=5)

    try:
        db.commit()
    except Exception:
        db.rollback()
        raise

    return {
        "message": (
            "If the address is eligible, a new verification code has been sent."
            if is_recovery
            else "A new verification code has been sent."
        ),
        "expires_in_seconds": 300,
        "resend_after_seconds": 60,
    }


@app.post("/api/auth/password/forgot", status_code=202)
def request_password_reset(
    payload: PasswordRecoveryRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    email = validate_email(payload.email)
    organization = get_default_organization(db)
    user = db.scalar(
        select(User).where(
            User.organization_id == organization.id,
            User.email == email,
            User.is_active.is_(True),
        )
    )
    if user is None:
        _limit_recovery_requests(request)
        return _recovery_start_response(
            _get_or_create_dummy_recovery_challenge(db, email, "password_reset")
        )

    destination = (
        user.recovery_email
        if user.recovery_email_verified and user.recovery_email
        else user.email
    )
    return _start_recovery_otp(
        db,
        destination,
        "password_reset",
        request,
        user_id=user.id,
    )


@app.post("/api/auth/password/reset")
def reset_password(
    payload: PasswordResetRequest,
    db: Session = Depends(get_db),
):
    try:
        password_hash = hash_password(payload.new_password)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    challenge, _now = _consume_otp(
        db,
        payload.challenge_id,
        payload.code,
        {"password_reset"},
    )
    user = db.get(User, challenge.user_id) if challenge.user_id else None
    if (
        user is None
        or not user.is_active
        or (
            challenge.email != user.email
            and not (
                user.recovery_email_verified
                and challenge.email == user.recovery_email
            )
        )
    ):
        db.commit()
        raise HTTPException(
            status_code=400,
            detail="This verification request is invalid. Start again.",
        )

    user.password_hash = password_hash
    revoked = revoke_user_sessions(db, user.id)
    add_audit(
        db,
        user,
        "password.reset",
        "user",
        str(user.id),
        f"Password reset; {revoked} sessions revoked.",
    )
    db.commit()

    notification_sent = True
    try:
        send_security_notification(
            user.email,
            "Your FinSight AI password was reset",
            "Your FinSight AI password was reset. All active sessions were signed out. "
            "If you did not make this change, contact your workspace administrator.",
        )
    except EmailDeliveryError:
        notification_sent = False

    return {
        "message": (
            "Password reset successfully. All active sessions were signed out."
            if notification_sent
            else "Password reset successfully, but the security notification could not be delivered."
        ),
        "notification_sent": notification_sent,
    }


@app.post("/api/auth/email/forgot", status_code=202)
def request_email_recovery(
    payload: EmailRecoveryRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    recovery_email = validate_email(payload.recovery_email)
    organization = get_default_organization(db)
    user_id = db.scalar(
        select(User.id).where(
            User.organization_id == organization.id,
            User.recovery_email == recovery_email,
            User.recovery_email_verified.is_(True),
            User.is_active.is_(True),
        ).order_by(User.id).limit(1)
    )
    if user_id is None:
        _limit_recovery_requests(request)
        return _recovery_start_response(
            _get_or_create_dummy_recovery_challenge(db, recovery_email, "forgot_email")
        )

    return _start_recovery_otp(
        db,
        recovery_email,
        "forgot_email",
        request,
        user_id=user_id,
    )


@app.post("/api/auth/email/forgot/verify")
def verify_email_recovery(
    payload: OTPVerifyRequest,
    db: Session = Depends(get_db),
):
    challenge, now = _consume_otp(
        db,
        payload.challenge_id,
        payload.code,
        {"forgot_email"},
    )
    organization = get_default_organization(db)
    emails = db.scalars(
        select(User.email).where(
            User.organization_id == organization.id,
            User.recovery_email == challenge.email,
            User.recovery_email_verified.is_(True),
            User.is_active.is_(True),
        )
    ).all()
    if not emails:
        db.commit()
        raise HTTPException(
            status_code=400,
            detail="This verification request is invalid. Start again.",
        )

    proof_token = secrets.token_urlsafe(32)
    db.add(
        EmailRecoveryProof(
            token_hash=hashlib.sha256(proof_token.encode("utf-8")).hexdigest(),
            recovery_email=challenge.email,
            expires_at=now + timedelta(minutes=5),
        )
    )
    db.commit()
    return {
        "proof_token": proof_token,
        "masked_emails": [_mask_email(email) for email in emails],
        "expires_in_seconds": 300,
    }


@app.post("/api/auth/email/forgot/reveal")
def reveal_recovered_emails(
    payload: EmailRecoveryRevealRequest,
    db: Session = Depends(get_db),
):
    token_hash = hashlib.sha256(payload.proof_token.encode("utf-8")).hexdigest()
    proof = db.get(EmailRecoveryProof, token_hash)
    now = datetime.now(timezone.utc)
    if (
        proof is None
        or proof.consumed_at is not None
        or _utc(proof.expires_at) <= now
    ):
        raise HTTPException(
            status_code=400,
            detail="This recovery confirmation is invalid or expired. Verify your code again.",
        )

    proof.consumed_at = now
    organization = get_default_organization(db)
    emails = db.scalars(
        select(User.email).where(
            User.organization_id == organization.id,
            User.recovery_email == proof.recovery_email,
            User.recovery_email_verified.is_(True),
            User.is_active.is_(True),
        )
    ).all()
    if not emails:
        db.commit()
        raise HTTPException(
            status_code=400,
            detail="This recovery confirmation is invalid or expired. Verify your code again.",
        )
    db.commit()
    return {"emails": emails}


@app.get("/api/auth/recovery-email")
def recovery_email_status(user: User = Depends(get_current_user)):
    verified = user.recovery_email_verified and bool(user.recovery_email)
    return {
        "verified": verified,
        "masked_email": _mask_email(user.recovery_email) if verified else None,
    }


@app.post("/api/auth/recovery-email", status_code=202)
def request_recovery_email_change(
    payload: RecoveryEmailChangeRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect.")

    recovery_email = validate_email(payload.recovery_email)
    if recovery_email == user.email:
        raise HTTPException(
            status_code=422,
            detail="Use an address different from your sign-in email.",
        )
    if user.recovery_email_verified and user.recovery_email == recovery_email:
        raise HTTPException(
            status_code=409,
            detail="This recovery email is already verified.",
        )

    return _issue_otp(
        db,
        recovery_email,
        "recovery_change",
        user_id=user.id,
    )


@app.post("/api/auth/recovery-email/verify")
def verify_recovery_email_change(
    payload: OTPVerifyRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    challenge, _now = _consume_otp(
        db,
        payload.challenge_id,
        payload.code,
        {"recovery_change"},
    )
    if challenge.user_id != user.id or challenge.email == user.email:
        db.commit()
        raise HTTPException(
            status_code=400,
            detail="This verification request is invalid. Start again.",
        )

    old_recovery_email = (
        user.recovery_email
        if user.recovery_email_verified
        else None
    )
    user.recovery_email = challenge.email
    user.recovery_email_verified = True
    add_audit(
        db,
        user,
        "recovery_email.changed",
        "user",
        str(user.id),
        "Recovery email changed and verified.",
    )
    db.commit()

    recipients = {user.email, challenge.email}
    if old_recovery_email:
        recipients.add(old_recovery_email)
    notification_sent = True
    for recipient in recipients:
        try:
            send_security_notification(
                recipient,
                "Your FinSight AI recovery email changed",
                "A recovery email for your FinSight AI account was changed. "
                "If you did not make this change, contact your workspace administrator.",
            )
        except EmailDeliveryError:
            notification_sent = False

    return {
        "message": (
            "Recovery email verified."
            if notification_sent
            else "Recovery email verified, but a security notification could not be delivered."
        ),
        "notification_sent": notification_sent,
        "verified": True,
        "masked_email": _mask_email(challenge.email),
    }


@app.get("/api/auth/me")
def me(
    user: User = Depends(get_current_user),
):
    return user_payload(user)


@app.post("/api/auth/password")
def change_password(
    payload: PasswordChange,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if not verify_password(
        payload.current_password,
        user.password_hash,
    ):
        raise HTTPException(
            status_code=400,
            detail="Current password is incorrect.",
        )

    try:
        user.password_hash = hash_password(
            payload.new_password
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        )

    revoked = revoke_user_sessions(
        db,
        user.id,
    )

    add_audit(
        db,
        user,
        "password.changed",
        "user",
        str(user.id),
        f"Password changed; {revoked} sessions revoked.",
    )

    db.commit()

    return {
        "message": (
            "Password changed. All existing sessions have been "
            "signed out; sign in again."
        )
    }


@app.post("/api/auth/logout")
def logout(
    credentials: HTTPAuthorizationCredentials | None = Depends(
        security_scheme
    ),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if credentials is not None:
        try:
            _user_id, token_id = decode_access_token(
                credentials.credentials
            )

            session = db.get(AuthSession, token_id)

            if (
                session
                and session.user_id == user.id
                and session.revoked_at is None
            ):
                session.revoked_at = datetime.now(timezone.utc)
                db.commit()

        except ValueError:
            pass

    return {
        "message": "Signed out successfully."
    }


@app.get("/api/ai/status")
def get_ai_status(
    user: User = Depends(get_current_user),
):
    status = ai_status()

    return {
        **status,
        "all_features_access": True,
        "retrieval": (
            "organization-scoped hybrid lexical + optional semantic vector search"
        ),
        "advanced_ml": get_capabilities(),
    }


def get_workspace_dataframe(
    db: Session,
    user: User,
) -> pd.DataFrame:
    return records_dataframe(
        db,
        user.organization_id,
    )


@app.get("/api/dashboard")
def dashboard(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    frame = get_workspace_dataframe(db, user)

    return {
        "summary": summary(frame),
        "variance": variance_table(frame),
        "anomalies": detect_anomalies(frame),
        "can_import": True,
    }


@app.get("/api/financials/summary")
def financial_summary(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return summary(
        get_workspace_dataframe(db, user)
    )


@app.get("/api/financials/variance")
def financial_variance(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return variance_table(
        get_workspace_dataframe(db, user)
    )


@app.get("/api/financials/anomalies")
def anomalies(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return detect_anomalies(
        get_workspace_dataframe(db, user)
    )


@app.post("/api/financials/import")
async def import_financials(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    filename = Path(
        PureWindowsPath(file.filename or "upload").name
    ).name

    if Path(filename).suffix.lower() not in {".csv", ".xlsx"}:
        raise HTTPException(
            status_code=400,
            detail="Import a CSV or XLSX financial dataset.",
        )

    content = await file.read(
        MAX_UPLOAD_MB * 1024 * 1024 + 1
    )

    if len(content) > MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(
            status_code=413,
            detail=f"Upload limit is {MAX_UPLOAD_MB} MB.",
        )

    if not content:
        raise HTTPException(
            status_code=400,
            detail="The uploaded file is empty.",
        )

    try:
        frame = parse_financial_upload(
            filename,
            content,
        )

        count = replace_financial_records(
            db,
            user.organization_id,
            frame,
        )

        add_audit(
            db,
            user,
            "financials.imported",
            "financial_dataset",
            detail=f"{filename}; {count} records",
        )

        db.commit()

        return {
            "message": "Financial dataset imported successfully.",
            "filename": filename,
            "records": count,
            "summary": summary(frame),
        }

    except ValueError as exc:
        db.rollback()

        raise HTTPException(
            status_code=422,
            detail=str(exc),
        )

    except Exception:
        db.rollback()

        raise HTTPException(
            status_code=400,
            detail="The file could not be processed. Check its format and columns.",
        )


@app.get("/api/forecast")
def forecast(
    periods: int = Query(4, ge=1, le=24),
    metric: str = Query(
        "actual",
        pattern="^(actual|budget|revenue)$",
    ),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    frame = get_workspace_dataframe(db, user)

    if (
        metric not in frame.columns
        or (
            metric == "revenue"
            and frame[metric].isna().all()
        )
    ):
        raise HTTPException(
            status_code=422,
            detail=f"The dataset has no usable {metric} values.",
        )

    history = aggregate_periods(frame, metric).to_dict(orient="records")

    return {
        "metric": metric,
        "history": [
            {
                "period": str(row["period"]),
                "value": round(float(row[metric]), 2),
                "kind": "actual",
            }
            for row in history
        ],
        "forecast": forecast_series(
            frame,
            periods,
            metric,
        ),
        "method": (
            "ordinary least-squares trend with residual-based "
            "95% indicative range"
        ),
        "warning": (
            "Forecasts are estimates for planning, not guarantees "
            "or investment recommendations."
        ),
    }


@app.post("/api/ml/forecast/run")
def run_ml_forecast(
    periods: int = Query(4, ge=1, le=24),
    metric: str = Query(
        "actual",
        pattern="^(actual|budget|revenue)$",
    ),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    frame = get_workspace_dataframe(db, user)

    try:
        result = train_forecast_model(
            frame,
            periods=periods,
            metric=metric,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        )

    run = MLRun(
        organization_id=user.organization_id,
        created_by=user.id,
        metric=metric,
        algorithm=result["algorithm"],
        training_points=result["training_points"],
        validation_points=result["validation_points"],
        metrics_json=json.dumps(
            result["evaluation"],
            separators=(",", ":"),
        ),
        forecast_json=json.dumps(
            result["forecast"],
            separators=(",", ":"),
        ),
        feature_metadata_json=json.dumps(
            {
                "features": result["features"],
                "training_history": result["history"],
            },
            separators=(",", ":"),
        ),
    )

    db.add(run)
    db.flush()

    add_audit(
        db,
        user,
        "ml.forecast_run",
        "ml_run",
        str(run.id),
        f"metric={metric}; algorithm={run.algorithm}",
    )

    db.commit()

    return {
        "run_id": run.id,
        **result,
    }


@app.get("/api/ml/runs")
def list_ml_runs(
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    runs = db.scalars(
        select(MLRun)
        .where(MLRun.organization_id == user.organization_id)
        .order_by(MLRun.created_at.desc())
        .limit(limit)
    ).all()

    return [
        {
            "id": run.id,
            "metric": run.metric,
            "algorithm": run.algorithm,
            "training_points": run.training_points,
            "validation_points": run.validation_points,
            "evaluation": json.loads(run.metrics_json),
            "forecast": json.loads(run.forecast_json),
            **json.loads(run.feature_metadata_json),
            "created_at": run.created_at.isoformat(),
        }
        for run in runs
    ]


@app.get("/api/ml/anomalies")
def ml_anomalies(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return detect_ml_anomalies(
        get_workspace_dataframe(db, user)
    )


@app.get("/api/ml/advanced/status")
def advanced_ml_status(
    user: User = Depends(get_current_user),
):
    return {
        **get_capabilities(),
        "retraining": scheduler_status(),
    }


@app.post("/api/ml/advanced/train")
def advanced_ml_train(
    metric: str = Query(
        "actual",
        pattern="^(actual|budget|revenue)$",
    ),
    periods: int = Query(4, ge=1, le=24),
    backend: str = Query(
        "auto",
        pattern="^(auto|pytorch|tensorflow|baseline)$",
    ),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        result = run_advanced_training(
            db,
            user.organization_id,
            user.id,
            get_workspace_dataframe(db, user),
            metric,
            periods,
            backend,
        )

        add_audit(
            db,
            user,
            "ml.advanced_training",
            "advanced_ml_run",
            str(result["run_id"]),
            f"backend={result['backend']}; promoted={result['promoted']}",
        )

        db.commit()

        if result.get("promoted"):
            activate_committed_promotion(
                db,
                user.organization_id,
                result,
            )

        return result

    except (ValueError, RuntimeError) as exc:
        db.rollback()

        raise HTTPException(
            status_code=422,
            detail=str(exc),
        )

    except Exception:
        db.rollback()

        raise HTTPException(
            status_code=503,
            detail=(
                "Advanced model training failed. "
                "Check optional ML dependencies and backend logs."
            ),
        )


@app.get("/api/ml/advanced/forecast")
def advanced_ml_forecast(
    periods: int = Query(4, ge=1, le=24),
    metric: str = Query(
        "actual",
        pattern="^(actual|budget|revenue)$",
    ),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    metadata_path = (
        MODEL_STORE_DIR
        / f"organization-{int(user.organization_id)}"
        / f"active-model-{metric}.json"
    )

    if not metadata_path.is_file():
        raise HTTPException(
            status_code=404,
            detail=(
                "No promoted advanced model is available for this metric. "
                "Train and promote a model first."
            ),
        )

    try:
        metadata = json.loads(
            metadata_path.read_text(encoding="utf-8")
        )

        if int(metadata.get("organization_id", -1)) != int(
            user.organization_id
        ):
            raise HTTPException(
                status_code=404,
                detail="No promoted model is available in this workspace.",
            )

        if metadata.get("metric") != metric:
            raise HTTPException(
                status_code=404,
                detail=f"No promoted model is available for {metric}.",
            )

        return forecast_saved_transformer(
            get_workspace_dataframe(db, user),
            metric,
            periods,
            metadata,
        )

    except HTTPException:
        raise

    except (ValueError, FileNotFoundError, KeyError) as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        )

    except Exception:
        raise HTTPException(
            status_code=503,
            detail=(
                "The promoted model could not be loaded. "
                "Check the model backend and artifact files."
            ),
        )


@app.get("/api/ml/advanced/runs")
def advanced_ml_runs(
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    runs = db.scalars(
        select(AdvancedMLRun)
        .where(
            AdvancedMLRun.organization_id == user.organization_id
        )
        .order_by(AdvancedMLRun.created_at.desc())
        .limit(limit)
    ).all()

    return [
        serialize_advanced_run(run)
        for run in runs
    ]


@app.post("/api/ml/advanced/drift")
def advanced_ml_drift(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return detect_drift(
        get_workspace_dataframe(db, user)
    )


@app.post("/api/ml/advanced/sentiment")
def financial_sentiment(
    payload: SentimentRequest,
    user: User = Depends(get_current_user),
):
    try:
        return analyze_financial_sentiment(
            payload.text
        )

    except ImportError:
        raise HTTPException(
            status_code=503,
            detail=(
                "Hugging Face Transformers is not installed. "
                "Install backend/requirements-ml.txt first."
            ),
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        )

    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail=(
                "Financial transformer could not load its model. "
                "Check model access and network connectivity. "
                f"{str(exc)[:160]}"
            ),
        )


@app.get("/api/ml/advanced/retraining")
def advanced_retraining_status(
    user: User = Depends(get_current_user),
):
    return scheduler_status()


@app.post("/api/ml/advanced/retraining/run")
def run_manual_retraining(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        result = run_advanced_training(
            db,
            user.organization_id,
            user.id,
            get_workspace_dataframe(db, user),
            "actual",
            4,
            "auto",
        )

        add_audit(
            db,
            user,
            "ml.retraining_manual",
            "advanced_ml_run",
            str(result["run_id"]),
            f"promoted={result['promoted']}",
        )

        db.commit()

        if result.get("promoted"):
            activate_committed_promotion(
                db,
                user.organization_id,
                result,
            )

        return result

    except Exception as exc:
        db.rollback()

        raise HTTPException(
            status_code=422,
            detail=str(exc)[:300],
        )


@app.post("/api/scenario")
def scenario(
    payload: ScenarioRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return scenario_analysis(
        get_workspace_dataframe(db, user),
        payload.cost_change_pct,
        payload.revenue,
        payload.revenue_change_pct,
    )


@app.post("/api/documents/upload")
async def upload_document(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    filename = Path(
        PureWindowsPath(file.filename or "document").name
    ).name

    if Path(filename).suffix.lower() not in {
        ".pdf",
        ".txt",
        ".md",
    }:
        raise HTTPException(
            status_code=400,
            detail="Upload a PDF, TXT or Markdown document.",
        )

    content = await file.read(
        MAX_UPLOAD_MB * 1024 * 1024 + 1
    )

    if len(content) > MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(
            status_code=413,
            detail=f"Upload limit is {MAX_UPLOAD_MB} MB.",
        )

    try:
        result = ingest_document(
            db,
            user.organization_id,
            user.id,
            filename,
            content,
        )

        add_audit(
            db,
            user,
            "document.indexed",
            "document",
            str(result["document_id"]),
            f"{filename}; {result['chunks']} chunks",
        )

        db.commit()

        return {
            "message": "Document indexed.",
            **result,
        }

    except ValueError as exc:
        db.rollback()

        raise HTTPException(
            status_code=422,
            detail=str(exc),
        )

    except Exception:
        db.rollback()

        raise HTTPException(
            status_code=400,
            detail="The document could not be processed.",
        )


@app.get("/api/documents")
def documents(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return list_documents(
        db,
        user.organization_id,
    )


@app.get("/api/documents/search")
def document_search(
    q: str = Query(
        ...,
        min_length=3,
        max_length=1000,
    ),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    results, backend = hybrid_search_documents(
        db,
        user.organization_id,
        q,
    )

    return {
        "query": q,
        "results": results,
        "retrieval_backend": backend,
    }


@app.post("/api/chat")
def chat(
    request: ChatRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    frame = get_workspace_dataframe(db, user)

    return run_financial_agent(
        db,
        user.organization_id,
        request.question,
        frame,
    )


@app.get("/api/reports/excel")
def excel_report(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    add_audit(
        db,
        user,
        "report.exported",
        "report",
        detail="Excel financial report generated.",
    )

    db.commit()

    data = build_report(
        get_workspace_dataframe(db, user)
    )

    return StreamingResponse(
        iter([data]),
        media_type=(
            "application/vnd.openxmlformats-officedocument."
            "spreadsheetml.sheet"
        ),
        headers={
            "Content-Disposition": (
                "attachment; filename=finsight-financial-report.xlsx"
            )
        },
    )


@app.get("/api/admin/users")
def admin_users(
    db: Session = Depends(get_db),
    user: User = Depends(require_admin),
):
    users = db.scalars(
        select(User)
        .where(User.organization_id == user.organization_id)
        .order_by(User.created_at.desc())
    ).all()

    return [
        user_payload(item)
        for item in users
    ]


@app.post("/api/admin/users", status_code=201)
def create_user(
    payload: UserCreate,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    email = validate_email(payload.email)

    try:
        password_hash = hash_password(
            payload.password
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        )

    new_user = User(
        organization_id=admin.organization_id,
        email=email,
        full_name=payload.full_name.strip(),
        password_hash=password_hash,
        role=payload.role,
        is_active=True,
    )

    db.add(new_user)

    try:
        db.flush()

        add_audit(
            db,
            admin,
            "user.created",
            "user",
            str(new_user.id),
            f"{email}; role={payload.role}",
        )

        db.commit()
        db.refresh(new_user)

        return user_payload(new_user)

    except IntegrityError:
        db.rollback()

        raise HTTPException(
            status_code=409,
            detail="A user with this email already exists in the workspace.",
        )


@app.patch("/api/admin/users/{user_id}")
def update_user(
    user_id: int,
    payload: UserUpdate,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    target = db.scalar(
        select(User).where(
            User.id == user_id,
            User.organization_id == admin.organization_id,
        )
    )

    if target is None:
        raise HTTPException(
            status_code=404,
            detail="User not found.",
        )

    changes = payload.model_dump(
        exclude_unset=True,
        exclude_none=True,
    )

    if (
        target.id == admin.id
        and changes.get("is_active") is False
    ):
        raise HTTPException(
            status_code=400,
            detail="You cannot deactivate your own administrator account.",
        )

    if (
        target.role == "admin"
        and changes.get("role") == "user"
    ):
        admin_count = (
            db.scalar(
                select(func.count(User.id)).where(
                    User.organization_id == admin.organization_id,
                    User.role == "admin",
                    User.is_active.is_(True),
                )
            )
            or 0
        )

        if admin_count <= 1:
            raise HTTPException(
                status_code=400,
                detail=(
                    "The workspace must retain at least one "
                    "active administrator."
                ),
            )

    if changes.get("is_active") is False:
        revoke_user_sessions(
            db,
            target.id,
        )

    for key, value in changes.items():
        setattr(target, key, value)

    add_audit(
        db,
        admin,
        "user.updated",
        "user",
        str(target.id),
        ", ".join(
            f"{key}={value}"
            for key, value in changes.items()
        ),
    )

    db.commit()
    db.refresh(target)

    return user_payload(target)


@app.get("/api/admin/audit")
def admin_audit(
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    logs = db.scalars(
        select(AuditLog)
        .where(
            AuditLog.organization_id == admin.organization_id
        )
        .order_by(AuditLog.created_at.desc())
        .limit(limit)
    ).all()

    return [
        {
            "id": row.id,
            "actor_user_id": row.actor_user_id,
            "action": row.action,
            "target_type": row.target_type,
            "target_id": row.target_id,
            "detail": row.detail,
            "created_at": row.created_at.isoformat(),
        }
        for row in logs
    ]


@app.get("/api/admin/overview")
def admin_overview(
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    all_users = (
        db.scalar(
            select(func.count(User.id)).where(
                User.organization_id == admin.organization_id
            )
        )
        or 0
    )

    return {
        "users": all_users,
        "active_users": (
            db.scalar(
                select(func.count(User.id)).where(
                    User.organization_id == admin.organization_id,
                    User.is_active.is_(True),
                )
            )
            or 0
        ),
        "documents": (
            db.scalar(
                select(func.count(Document.id)).where(
                    Document.organization_id == admin.organization_id
                )
            )
            or 0
        ),
        "financial_records": (
            db.scalar(
                select(func.count(FinancialRecord.id)).where(
                    FinancialRecord.organization_id == admin.organization_id
                )
            )
            or 0
        ),
    }
