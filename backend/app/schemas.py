from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator


class BootstrapRequest(BaseModel):
    email: str = Field(min_length=5, max_length=320)
    full_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=12, max_length=128)
    bootstrap_secret: str = Field(default="", max_length=128)

    @field_validator("full_name")
    @classmethod
    def clean_full_name(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise ValueError("Full name must contain at least two non-space characters.")
        return value


class LoginRequest(BaseModel):
    email: str = Field(min_length=5, max_length=320)
    password: str = Field(min_length=1, max_length=128)


class UserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=5, max_length=320)
    full_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=12, max_length=128)
    role: str = "user"

    @field_validator("full_name")
    @classmethod
    def clean_full_name(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise ValueError("Full name must contain at least two non-space characters.")
        return value

    @field_validator("role")
    @classmethod
    def valid_role(cls, value: str) -> str:
        if value not in {"admin", "user"}:
            raise ValueError("Role must be admin or user.")
        return value

class UserUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: str | None = None
    is_active: bool | None = None

    @field_validator("role")
    @classmethod
    def valid_role(cls, value: str | None) -> str | None:
        if value is not None and value not in {"admin", "user"}:
            raise ValueError("Role must be admin or user.")
        return value

class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    email: str
    full_name: str
    role: str
    is_active: bool
    created_at: str | None = None


class ChatRequest(BaseModel):
    question: str = Field(min_length=3, max_length=2000)


class ScenarioRequest(BaseModel):
    cost_change_pct: float = Field(default=0, ge=-100, le=500)
    revenue: float = Field(default=0, ge=0, le=1_000_000_000_000)
    revenue_change_pct: float = Field(default=0, ge=-100, le=500)


class ChatResponse(BaseModel):
    answer: str
    intent: str
    sources: list[str] = Field(default_factory=list)
    analysis: dict = Field(default_factory=dict)
    mode: str = "deterministic"


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=12, max_length=128)


class SentimentRequest(BaseModel):
    text: str = Field(min_length=1, max_length=12000)


class RegisterRequest(BaseModel):
    email: str = Field(min_length=5, max_length=320)
    full_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=12, max_length=128)

    @field_validator("full_name")
    @classmethod
    def clean_full_name(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise ValueError("Full name must contain at least two non-space characters.")
        return value


class OTPVerifyRequest(BaseModel):
    challenge_id: str = Field(min_length=32, max_length=64)
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


class OTPResendRequest(BaseModel):
    challenge_id: str = Field(min_length=32, max_length=64)


class PasswordRecoveryRequest(BaseModel):
    email: str = Field(min_length=5, max_length=320)


class PasswordResetRequest(OTPVerifyRequest):
    new_password: str = Field(min_length=12, max_length=128)


class EmailRecoveryRequest(BaseModel):
    recovery_email: str = Field(min_length=5, max_length=320)


class EmailRecoveryRevealRequest(BaseModel):
    proof_token: str = Field(min_length=32, max_length=128)


class RecoveryEmailChangeRequest(EmailRecoveryRequest):
    current_password: str = Field(min_length=1, max_length=128)
