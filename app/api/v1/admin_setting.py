from typing import Annotated

from fastapi import APIRouter, File, UploadFile, status

from app.core.deps import DBSession, RequireSchoolAdmin
from app.schemas.admin_settings import (
    AdminProfileUpdateRequest,
    ChangePasswordRequest,
    ResultDisplaySettingsUpdateRequest,
    SchoolSettingsResponse,
    UpdateSchoolSettingsRequest,
)
from app.services.admin_settings_service import AdminSettingsService

router = APIRouter(
    prefix="/school-admin/settings",
    tags=["School Admin Settings"],
)

service = AdminSettingsService()


# ============================================================
# GET SCHOOL SETTINGS
# ============================================================


@router.get(
    "",
    response_model=SchoolSettingsResponse,
)
async def get_school_settings(
    db: DBSession,
    current_user: RequireSchoolAdmin,
):
    return await service.get_settings(
        db=db,
        school_id=current_user.school_id,
    )


# ============================================================
# UPDATE SCHOOL PROFILE
# ============================================================


@router.put(
    "",
    response_model=SchoolSettingsResponse,
)
async def update_school_settings(
    payload: UpdateSchoolSettingsRequest,
    db: DBSession,
    current_user: RequireSchoolAdmin,
):
    return await service.update_settings(
        db=db,
        school_id=current_user.school_id,
        payload=payload,
    )


@router.put(
    "/result-display",
    response_model=SchoolSettingsResponse,
)
async def update_result_display_settings(
    payload: ResultDisplaySettingsUpdateRequest,
    db: DBSession,
    current_user: RequireSchoolAdmin,
):
    return await service.update_settings(
        db=db,
        school_id=current_user.school_id,
        payload=payload,
    )


# ============================================================
# CHANGE PASSWORD
# ============================================================


@router.put(
    "/password",
    status_code=status.HTTP_200_OK,
)
async def change_password(
    payload: ChangePasswordRequest,
    db: DBSession,
    current_user: RequireSchoolAdmin,
):
    await service.change_password(
        db=db,
        user_id=current_user.id,
        payload=payload,
    )

    return {"message": "Password updated successfully."}


# ============================================================
# UPLOAD SCHOOL LOGO
# ============================================================


@router.post(
    "/logo",
)
async def upload_logo(
    db: DBSession,
    current_user: RequireSchoolAdmin,
    logo: Annotated[UploadFile, File()],
):
    """
    Upload school logo.

    Service should:
        • validate image
        • upload to storage
        • save logo_url
    """
    return await service.upload_logo(
        db=db,
        school_id=current_user.school_id,
        file=logo,
    )


@router.post("/stamp")
async def upload_official_stamp(
    db: DBSession,
    current_user: RequireSchoolAdmin,
    stamp: Annotated[UploadFile, File()],
):
    """Upload or replace the official stamp printed on student report cards."""
    return await service.upload_official_stamp(
        db=db,
        school_id=current_user.school_id,
        file=stamp,
    )


@router.get("/admin-profile")
async def get_admin_profile(current_user: RequireSchoolAdmin):
    return {
        "first_name": current_user.first_name or "",
        "last_name": current_user.last_name or "",
    }


@router.put("/admin-profile")
async def update_admin_profile(
    payload: AdminProfileUpdateRequest,
    db: DBSession,
    current_user: RequireSchoolAdmin,
):
    current_user.first_name = payload.first_name.strip()
    current_user.last_name = payload.last_name.strip()
    await db.commit()
    await db.refresh(current_user)
    return {
        "message": "Administrator name updated successfully.",
        "first_name": current_user.first_name,
        "last_name": current_user.last_name,
    }
