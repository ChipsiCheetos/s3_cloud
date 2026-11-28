import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class UserCreateSchema(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class UserResponseSchema(BaseModel):
    id: uuid.UUID
    email: EmailStr

    model_config = ConfigDict(from_attributes=True)


class UserInProductSchema(BaseModel):
    id: uuid.UUID
    email: EmailStr

    model_config = ConfigDict(from_attributes=True)


class FileResponseSchema(BaseModel):
    id: uuid.UUID
    original_name: str
    checksum: str = Field(validation_alias="sha256")
    size_bytes: int
    mime_type: str
    expires_at: datetime | None
    created_at: datetime
    max_downloads: int | None = None
    download_count: int
    is_password_protected: bool
    owner_id: uuid.UUID

    model_config = ConfigDict(from_attributes=True)


class StatusResponseSchema(BaseModel):
    status: str = "ok"
