import logging
from time import perf_counter
from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUser, DBSession
from app.db.database import get_db
from app.models.user import UserRole
from app.schemas.auth import (
    ForgotPasswordRequest,
    LoginRequest,
    RegisterRequest,
    RegisterResponse,
    ResetPasswordRequest,
    VendorLoginRequest,
)
from app.schemas.user import UserOut
from app.schemas.vendor_register import VendorRegisterRequest, VendorRegisterResponse
from app.services.auth_service import AuthService
from app.services.user_service import userservice

router = APIRouter(prefix="/auth", tags=["Auth"])

auth_service = AuthService()
logger = logging.getLogger(__name__)


# =====================================================
# REGISTER USER (INVITE-BASED ONLY)
# =====================================================


@router.post("/register")
async def register(
    response: Response,
    payload: RegisterRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    user = await auth_service.register(
        db=db,
        email=payload.email,
        password=payload.password,
        username=payload.username,
    )

    if not user:
        raise HTTPException(
            status_code=400,
            detail="Invalid or expired invite code",
        )

    # 🔐 AUTO LOGIN AFTER REGISTER
    result = await auth_service.login(
        db,
        payload.username,
        payload.password,
    )

    if not result:
        raise HTTPException(
            status_code=500,
            detail="Account created but login failed",
        )

    # 🍪 set refresh token cookie
    response.set_cookie(
        key="refresh_token",
        value=result["refresh_token"],
        httponly=True,
        secure=True,
        samesite="none",
        max_age=60 * 60 * 24 * 30,
    )

    return {
        "access_token": result["access_token"],
        "user": result["user"],
    }


@router.post(
    "/vendor/register",
    response_model=VendorRegisterResponse,
    status_code=status.HTTP_201_CREATED,
)
async def register_vendor(
    payload: VendorRegisterRequest,
    db: DBSession,
):
    """
    Register a brand-new vendor account.

    This creates a normal LERNA user with role=VENDOR.
    The vendor profile/store is created later from the vendor dashboard.
    """
    existing = await userservice.get_by_email(db, payload.email)

    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email already exists",
        )

    await userservice.create_vendor_user(
        db=db,
        email=payload.email,
        password=payload.password,
        username=payload.first_name.lower() + "_" + payload.last_name.lower(),
    )

    return VendorRegisterResponse(
        message="Vendor account created successfully",
        email=payload.email,
    )


@router.post("/vendor/login")
async def vendor_login(
    payload: VendorLoginRequest,
    response: Response,
    db: DBSession,
):
    result = await auth_service.vendor_login(
        db=db,
        email=payload.email,
        password=payload.password,
    )

    if not result:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid vendor credentials",
        )

    response.set_cookie(
        key="refresh_token",
        value=result["refresh_token"],
        httponly=True,
        secure=True,
        samesite="none",
        max_age=60 * 60 * 24 * 30,
    )

    return {
        "access_token": result["access_token"],
        "user": result["user"],
    }


# =====================================================
# LOGIN
# =====================================================
@router.post("/login")
async def login(
    payload: LoginRequest,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    started_at = perf_counter()
    logger.info("auth.login.request_started")

    try:
        result = await auth_service.login(
            db,
            payload.username,
            payload.password,
        )

        if not result:
            raise HTTPException(
                status_code=400,
                detail="Invalid credentials",
            )

        response.set_cookie(
            key="refresh_token",
            value=result["refresh_token"],
            httponly=True,
            secure=True,
            samesite="none",
            max_age=60 * 60 * 24 * 30,
        )

        return {
            "access_token": result["access_token"],
            "user": result["user"],
        }
    except HTTPException:
        raise
    except Exception:
        logger.exception("auth.login.request_failed")
        raise
    finally:
        logger.info(
            "auth.login.request_finished duration_ms=%.2f",
            (perf_counter() - started_at) * 1000,
        )


@router.post("/refresh")
async def refresh(
    db: Annotated[
        AsyncSession,
        Depends(get_db),
    ],
    refresh_token: str | None = Cookie(default=None),
):
    if not refresh_token:
        raise HTTPException(
            status_code=401,
            detail="Missing refresh token",
        )

    access_token = await auth_service.refresh_access_token(
        db,
        refresh_token,
    )

    if not access_token:
        raise HTTPException(
            status_code=401,
            detail="Invalid refresh token",
        )

    return {"access_token": access_token}


@router.post("/logout")
async def logout(
    response: Response,
):
    response.delete_cookie(
        key="refresh_token",
        secure=True,
        httponly=True,
        samesite="none",
    )

    return {"message": "Logged out"}


@router.post("/forgot-password")
async def forgot_password(
    payload: ForgotPasswordRequest,
    db: AsyncSession = Depends(get_db),
):
    await auth_service.forgot_password(db, payload.email)

    return {"message": "If account exists, reset link sent"}


@router.post("/reset-password")
async def reset_password(
    payload: ResetPasswordRequest,
    db: AsyncSession = Depends(get_db),
):
    success = await auth_service.reset_password(
        db,
        payload.token,
        payload.password,
    )

    if not success:
        raise HTTPException(
            status_code=400,
            detail="Invalid or expired token",
        )

    return {"message": "Password updated successfully"}


@router.get("/me", response_model=UserOut)
async def get_current_user(current_user: CurrentUser):
    return current_user
