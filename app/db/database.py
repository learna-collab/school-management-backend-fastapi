from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import settings

# The engine and pool are process-wide. Do not create engines inside request
# handlers or repositories. Each ASGI worker owns its own bounded pool.
engine = create_async_engine(
    settings.database_url,
    echo=settings.db_sql_echo,
    pool_pre_ping=True,
    pool_size=settings.db_pool_size,
    max_overflow=settings.db_max_overflow,
    pool_timeout=settings.db_pool_timeout_seconds,
    pool_recycle=settings.db_pool_recycle_seconds,
    pool_use_lifo=True,
)

async_session_local = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Yield one request-scoped session and keep request writes atomic.

    Repositories may flush to obtain generated values, but the normal request
    dependency owns the final commit. Explicit service-level commits remain
    supported for existing workflows that intentionally commit internally.
    """
    async with async_session_local() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
