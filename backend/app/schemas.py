from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def _validate_identifier_fields(identifier: str | None, email: str | None) -> None:
    if not identifier and not email:
        raise ValueError("A username or email address is required.")
    if identifier and email and identifier.strip().lower() != email.strip().lower():
        raise ValueError("Provide either identifier or email, not conflicting values.")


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
    identifier: str | None = Field(default=None, min_length=3, max_length=320)
    email: str | None = Field(default=None, min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=128)

    @model_validator(mode="after")
    def require_identifier(self):
        _validate_identifier_fields(self.identifier, self.email)
        return self


class UserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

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

class UserUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_active: bool | None = None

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
    identifier: str | None = Field(default=None, min_length=3, max_length=320)
    email: str | None = Field(default=None, min_length=3, max_length=320)
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    password: str = Field(min_length=12, max_length=128)

    @model_validator(mode="after")
    def require_identifier(self):
        _validate_identifier_fields(self.identifier, self.email)
        return self

    @field_validator("full_name")
    @classmethod
    def clean_full_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if len(value) < 2:
            raise ValueError("Full name must contain at least two non-space characters.")
        return value


class PasswordRecoveryRequest(BaseModel):
    identifier: str | None = Field(default=None, min_length=3, max_length=320)
    email: str | None = Field(default=None, min_length=3, max_length=320)

    @model_validator(mode="after")
    def require_identifier(self):
        _validate_identifier_fields(self.identifier, self.email)
        return self


class PasswordRecoveryComplete(BaseModel):
    identifier: str | None = Field(default=None, min_length=3, max_length=320)
    email: str | None = Field(default=None, min_length=3, max_length=320)
    recovery_credential: str = Field(min_length=40, max_length=128)
    new_password: str = Field(min_length=12, max_length=128)

    @model_validator(mode="after")
    def require_identifier(self):
        _validate_identifier_fields(self.identifier, self.email)
        return self
