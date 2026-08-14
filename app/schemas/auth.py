from __future__ import annotations

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    display_name: str = Field(default="", max_length=120)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: EmailStr
    display_name: str
    default_vastu_strictness: str


class SettingsUpdate(BaseModel):
    display_name: str | None = None
    default_vastu_strictness: str | None = Field(
        default=None, pattern="^(soft|balanced|strict)$"
    )


class ApiMessage(BaseModel):
    ok: bool = True
    message: str
