from uuid import UUID

from fastapi import HTTPException, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.admin_settings_repository import AdminSettingsRepository
from app.schemas.admin_settings import (
    ChangePasswordRequest,
    ResultDisplaySettingsUpdateRequest,
    ResultScoreRatioUpdateRequest,
    UpdateSchoolSettingsRequest,
)
from app.services.cloudinary_service import cloudinary_service
from app.utils.helper import hash_password, verify_password


class AdminSettingsService:
    """Business logic for School Admin settings."""

    def __init__(self):
        self.repository = AdminSettingsRepository()

    # =====================================================
    # SETTINGS
    # =====================================================

    async def get_settings(
        self,
        db: AsyncSession,
        school_id: UUID,
    ):
        school = await self.repository.get_school(
            db,
            school_id,
        )

        if not school:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="School not found.",
            )

        return school

    async def update_settings(
        self,
        db: AsyncSession,
        school_id: UUID,
        payload: UpdateSchoolSettingsRequest | ResultDisplaySettingsUpdateRequest | ResultScoreRatioUpdateRequest,
    ):
        school = await self.repository.get_school(
            db,
            school_id,
        )

        if not school:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="School not found.",
            )

        return await self.repository.update_school(
            db=db,
            school=school,
            **payload.model_dump(exclude_unset=True),
        )

    # =====================================================
    # PASSWORD
    # =====================================================

    async def change_password(
        self,
        db: AsyncSession,
        user_id: UUID,
        payload: ChangePasswordRequest,
    ):
        user = await self.repository.get_user(
            db,
            user_id,
        )

        if not user:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="User not found.",
            )

        current_hash = user.password_hash or (
            user.credential.password if user.credential else None
        )

        if current_hash is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Password not configured.",
            )

        if not verify_password(
            payload.current_password,
            current_hash,
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Current password is incorrect.",
            )

        if verify_password(
            payload.new_password,
            current_hash,
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="New password must be different from the current password.",
            )

        new_hash = hash_password(
            payload.new_password,
        )

        await self.repository.update_user_password(
            db=db,
            user=user,
            password_hash=new_hash,
        )

        return {"message": "Password updated successfully."}

    # =====================================================
    # LOGO
    # =====================================================

    async def upload_logo(
        self,
        db: AsyncSession,
        school_id: UUID,
        file: UploadFile,
    ):
        if not file.content_type or file.content_type.lower() not in {
            "image/jpeg", "image/png", "image/webp", "image/gif"
        }:
            raise HTTPException(
                status_code=400,
                detail="Only image files are allowed.",
            )

        school = await self.repository.get_school(
            db,
            school_id,
        )
        if not school:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="School not found.",
            )

        upload_result = await cloudinary_service.upload_file(
            file=file,
            folder="schools/logos",
            public_id=str(school_id),
            resource_type="image",
        )
        # CloudinaryService returns metadata, not a URL string. Persist the
        # secure URL and pass the School instance expected by the repository.
        logo_url = upload_result.get("url")
        if not logo_url:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Logo storage did not return a secure URL.",
            )

        school = await self.repository.update_logo(
            db=db,
            school=school,
            logo_url=logo_url,
        )

        return {
            "message": "School logo uploaded successfully.",
            "logo_url": school.logo_url,
        }

    async def upload_official_stamp(
        self,
        db: AsyncSession,
        school_id: UUID,
        file: UploadFile,
    ):
        if not file.content_type or file.content_type.lower() not in {
            "image/png",
            "image/jpeg",
            "image/jpg",
            "image/webp",
        }:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Only PNG, JPEG, and WebP stamp images are allowed.",
            )

        if file.size is not None and file.size > 5 * 1024 * 1024:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail="The school stamp image must be 5 MB or smaller.",
            )

        school = await self.repository.get_school(db, school_id)
        if not school:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="School not found.",
            )

        uploaded = await cloudinary_service.upload_file(
            file=file,
            folder="schools/stamps",
            public_id=str(school_id),
            resource_type="image",
        )
        stamp_url = uploaded.get("url")
        if not stamp_url:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Stamp storage did not return a secure URL.",
            )

        school = await self.repository.update_official_stamp(
            db=db,
            school=school,
            stamp_url=stamp_url,
        )
        return {
            "message": "Official school stamp uploaded successfully.",
            "official_stamp_url": school.official_stamp_url,
        }
