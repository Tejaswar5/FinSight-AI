
from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path, PureWindowsPath
import hashlib
import hmac
import json
import secrets
import re
import time

import pandas as pd
from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import func, select, update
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
    JWT_SECRET,
    MAX_UPLOAD_MB,
    UPLOAD_DIR,
    MODEL_STORE_DIR,
)
from .database import Base, SessionLocal, engine, get_db, migrate_super_admin_index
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
    FinancialRecord,
    MLRun,
    Organization,
    PasswordRecoveryCredential,
    User,
)
from .reports import build_report
from .schemas import (
    BootstrapRequest,
    ChatRequest,
    LoginRequest,
    PasswordRecoveryComplete,
    PasswordRecoveryRequest,
    PasswordChange,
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
    normalize_login_identifier,
    validate_password,
    verify_password,
)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    migrate_super_admin_index(engine)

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
_registration_attempts: dict[str, list[float]] = {}
_password_help_attempts: dict[str, list[float]] = {}
_password_recovery_attempts: dict[str, list[float]] = {}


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
    is_email = "@" in user.email
    return {
        "id": user.id,
        "identifier": user.email,
        "email": user.email if is_email else None,
        "username": None if is_email else user.email,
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


def validate_login_identifier(value: str) -> str:
    try:
        return normalize_login_identifier(value)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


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


def _limit_requests(
    attempts_by_key: dict[str, list[float]],
    key: str,
    *,
    limit: int,
    window_seconds: int,
    detail: str,
) -> None:
    now = time.monotonic()
    attempts = [stamp for stamp in attempts_by_key.get(key, []) if now - stamp < window_seconds]
    if len(attempts) >= limit:
        attempts_by_key[key] = attempts
        raise HTTPException(status_code=429, detail=detail)
    attempts.append(now)
    attempts_by_key[key] = attempts


def _request_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _recovery_credential_digest(credential: str) -> str:
    return hmac.new(
        JWT_SECRET.encode("utf-8"),
        credential.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


@app.post("/api/auth/register", status_code=201)
def register(
    payload: RegisterRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    _limit_requests(
        _registration_attempts,
        _request_ip(request),
        limit=30,
        window_seconds=3600,
        detail="Too many registration requests. Try again later.",
    )
    identifier = validate_login_identifier(
        payload.identifier or payload.email or ""
    )
    organization = get_default_organization(db)
    active_admin_id = db.scalar(
        select(User.id).where(
            User.organization_id == organization.id,
            User.role == "admin",
            User.is_active.is_(True),
        )
    )
    if active_admin_id is None:
        raise HTTPException(
            status_code=503,
            detail="Workspace registration is unavailable. Contact the workspace owner.",
        )

    try:
        password_hash = hash_password(payload.password)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    existing_user = db.scalar(
        select(User.id).where(
            User.organization_id == organization.id,
            User.email == identifier,
        )
    )
    if existing_user is not None:
        raise HTTPException(
            status_code=409,
            detail="That username or email address is already in use.",
        )

    full_name = (payload.full_name or identifier.split("@", 1)[0]).strip()
    if len(full_name) < 2:
        full_name = "FinSight User"
    user = User(
        organization_id=organization.id,
        email=identifier,
        full_name=full_name[:120],
        password_hash=password_hash,
        role="user",
        is_active=True,
    )
    db.add(user)
    try:
        db.flush()
        db.add(
            AuditLog(
                organization_id=organization.id,
                action="account.registered",
                target_type="user",
                target_id=str(user.id),
                detail="Self-registration completed.",
            )
        )
        db.commit()
        db.refresh(user)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="That username or email address is already in use.",
        ) from exc

    return {
        "message": "Account created. You can sign in now.",
        "user": user_payload(user),
    }


@app.post("/api/auth/login")
def login(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    ip = _request_ip(request)
    _limit_requests(
        _login_attempts,
        ip,
        limit=10,
        window_seconds=60,
        detail="Too many sign-in attempts. Try again in one minute.",
    )
    identifier = validate_login_identifier(
        payload.identifier or payload.email or ""
    )
    organization = get_default_organization(db)
    user = db.scalar(
        select(User).where(
            User.organization_id == organization.id,
            User.email == identifier,
        )
    )
    if user is None or not verify_password(payload.password, user.password_hash) or not user.is_active:
        raise HTTPException(status_code=401, detail="Username/email or password is incorrect.")

    _login_attempts.pop(ip, None)
    user.last_login_at = datetime.now(timezone.utc)
    token, expires = issue_access_token(db, user)
    db.commit()
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_at": expires.isoformat(),
        "user": user_payload(user),
    }


@app.post("/api/auth/password/forgot", status_code=202)
def request_password_recovery_instructions(
    payload: PasswordRecoveryRequest,
    request: Request,
):
    _limit_requests(
        _password_help_attempts,
        _request_ip(request),
        limit=20,
        window_seconds=60,
        detail="Too many recovery requests. Try again in one minute.",
    )
    validate_login_identifier(payload.identifier or payload.email or "")
    return {
        "message": (
            "Contact your workspace administrator to verify your identity and "
            "request a password recovery credential. This request does not "
            "reveal account status."
        )
    }


@app.post("/api/admin/users/{user_id}/password-recovery", status_code=201)
def issue_password_recovery_credential(
    user_id: int,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    _limit_requests(
        _password_recovery_attempts,
        f"admin:{admin.id}",
        limit=10,
        window_seconds=60,
        detail="Too many recovery credentials have been issued. Try again later.",
    )
    _limit_requests(
        _password_recovery_attempts,
        f"ip:{_request_ip(request)}",
        limit=20,
        window_seconds=60,
        detail="Too many recovery requests. Try again in one minute.",
    )
    target = db.scalar(
        select(User).where(
            User.id == user_id,
            User.organization_id == admin.organization_id,
        )
    )
    if target is None:
        raise HTTPException(status_code=404, detail="User not found.")
    if target.role == "admin":
        raise HTTPException(
            status_code=403,
            detail="Super administrator recovery must use the local server-side procedure.",
        )
    if not target.is_active:
        raise HTTPException(
            status_code=409,
            detail="Activate the account before issuing a recovery credential.",
        )

    now = datetime.now(timezone.utc)
    recent_issues = db.scalar(
        select(func.count(PasswordRecoveryCredential.credential_hash)).where(
            PasswordRecoveryCredential.user_id == target.id,
            PasswordRecoveryCredential.issued_by_user_id == admin.id,
            PasswordRecoveryCredential.created_at >= now - timedelta(minutes=15),
        )
    ) or 0
    if recent_issues >= 3:
        raise HTTPException(
            status_code=429,
            detail="Recovery issuance limit reached for this account. Try again later.",
        )

    credential = secrets.token_urlsafe(32)
    db.execute(
        update(PasswordRecoveryCredential)
        .where(
            PasswordRecoveryCredential.user_id == target.id,
            PasswordRecoveryCredential.consumed_at.is_(None),
        )
        .values(consumed_at=now)
    )
    db.add(
        PasswordRecoveryCredential(
            credential_hash=_recovery_credential_digest(credential),
            user_id=target.id,
            issued_by_user_id=admin.id,
            attempts=0,
            expires_at=now + timedelta(minutes=15),
            created_at=now,
        )
    )
    add_audit(
        db,
        admin,
        "user.password_recovery_issued",
        "user",
        str(target.id),
        "One-time recovery credential issued; expires in 15 minutes.",
    )
    db.commit()
    return {
        "recovery_credential": credential,
        "expires_in_seconds": 900,
        "message": (
            "Show this credential to the user once, preferably in person. "
            "It will not be stored or shown again."
        ),
    }


@app.post("/api/auth/password/recover")
def complete_password_recovery(
    payload: PasswordRecoveryComplete,
    request: Request,
    db: Session = Depends(get_db),
):
    _limit_requests(
        _password_recovery_attempts,
        f"ip:{_request_ip(request)}",
        limit=10,
        window_seconds=60,
        detail="Too many recovery attempts. Try again in one minute.",
    )
    identifier = validate_login_identifier(
        payload.identifier or payload.email or ""
    )
    try:
        validate_password(payload.new_password)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    digest = _recovery_credential_digest(payload.recovery_credential)
    now = datetime.now(timezone.utc)
    credential = db.scalar(
        select(PasswordRecoveryCredential)
        .where(PasswordRecoveryCredential.credential_hash == digest)
        .with_for_update()
    )
    invalid_detail = "Recovery credential is invalid or expired. Contact your workspace administrator."
    if (
        credential is None
        or credential.consumed_at is not None
        or credential.attempts >= 5
        or _utc(credential.expires_at) <= now
    ):
        raise HTTPException(status_code=400, detail=invalid_detail)

    user = db.get(User, credential.user_id)
    if (
        user is None
        or user.email != identifier
        or not user.is_active
        or user.role == "admin"
    ):
        next_attempts = credential.attempts + 1
        values = {"attempts": next_attempts}
        if next_attempts >= 5:
            values["consumed_at"] = now
        updated = db.execute(
            update(PasswordRecoveryCredential)
            .where(
                PasswordRecoveryCredential.credential_hash == digest,
                PasswordRecoveryCredential.consumed_at.is_(None),
                PasswordRecoveryCredential.attempts == credential.attempts,
                PasswordRecoveryCredential.expires_at > now,
            )
            .values(**values)
            .execution_options(synchronize_session=False)
        )
        if updated.rowcount:
            db.commit()
        else:
            db.rollback()
        raise HTTPException(status_code=400, detail=invalid_detail)

    try:
        password_hash = hash_password(payload.new_password)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    claimed = db.execute(
        update(PasswordRecoveryCredential)
        .where(
            PasswordRecoveryCredential.credential_hash == digest,
            PasswordRecoveryCredential.consumed_at.is_(None),
            PasswordRecoveryCredential.attempts < 5,
            PasswordRecoveryCredential.expires_at > now,
        )
        .values(consumed_at=now)
        .execution_options(synchronize_session=False)
    )
    if claimed.rowcount != 1:
        db.rollback()
        raise HTTPException(status_code=400, detail=invalid_detail)

    user.password_hash = password_hash
    revoked = revoke_user_sessions(db, user.id)
    db.add(
        AuditLog(
            organization_id=user.organization_id,
            actor_user_id=credential.issued_by_user_id,
            action="user.password_recovery_completed",
            target_type="user",
            target_id=str(user.id),
            detail=f"Password recovered; {revoked} sessions revoked.",
        )
    )
    token, expires = issue_access_token(db, user)
    db.commit()
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_at": expires.isoformat(),
        "user": user_payload(user),
        "message": "Password reset successfully. All previous sessions have been revoked.",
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
        role="user",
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
            f"{email}; role=user",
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

    if target.role == "admin" and changes.get("is_active") is False:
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
                    "The workspace must retain its active super administrator."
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
