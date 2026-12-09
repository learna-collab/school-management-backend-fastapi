from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field

# =====================================================
# SCHOOL SETTINGS
# =====================================================


class SchoolSettingsResponse(BaseModel):
    id: UUID

    name: str
    email: EmailStr
    phone: str

    address: str | None = None
    state: str | None = None
    website: str | None = None

    description: str | None = None

    contact_person: str | None = None
    whatsapp_number: str | None = None

    logo_url: str | None = None
    official_stamp_url: str | None = None
    show_result_positions: bool = True
    result_score_ratio: Literal["60:40", "50:50", "70:30"] = "60:40"

    subscription_plan: str
    code: str
    is_active: bool

    model_config = ConfigDict(from_attributes=True)


class UpdateSchoolSettingsRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=255)

    email: EmailStr

    phone: str = Field(..., min_length=7, max_length=50)

    address: str | None = Field(default=None, max_length=1000)

    state: str | None = Field(default=None, max_length=100)

    website: str | None = Field(default=None, max_length=255)

    description: str | None = Field(default=None, max_length=2000)

    contact_person: str | None = Field(default=None, max_length=255)

    whatsapp_number: str | None = Field(default=None, max_length=50)

    # Optional on the general settings form; the dedicated result-display
    # endpoint allows this preference to be changed independently.
    show_result_positions: bool | None = None


class ResultDisplaySettingsUpdateRequest(BaseModel):
    """School-level display preferences for published student results."""

    show_result_positions: bool


class ResultScoreRatioUpdateRequest(BaseModel):
    """School-level result allocation, represented as Exam:CA."""

    result_score_ratio: Literal["60:40", "50:50", "70:30"]


# =====================================================
# PASSWORD
# =====================================================


class ChangePasswordRequest(BaseModel):
    current_password: str

    new_password: str


# =====================================================
# LOGO
# =====================================================


class LogoUploadResponse(BaseModel):
    logo_url: str


# =====================================================
# GENERIC RESPONSE
# =====================================================


class MessageResponse(BaseModel):
    message: str


class AdminProfileUpdateRequest(BaseModel):
    first_name: str = Field(..., min_length=1, max_length=100)
    last_name: str = Field(..., min_length=1, max_length=100)
