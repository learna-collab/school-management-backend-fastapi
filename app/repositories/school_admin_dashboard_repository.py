from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import joinedload, selectinload

from app.models.academic_session import AcademicSession
from app.models.attendance_record import AttendanceRecord
from app.models.attendance_sheet import AttendanceSheet
from app.models.classes import Class
from app.models.result_batch import ResultBatch
from app.models.school import School
from app.models.school_academic_period import SchoolAcademicPeriod
from app.models.subject import Subject
from app.models.terms import Term
from app.models.user import User, UserRole


class SchoolAdminDashboardRepository:
    # =====================================================
    # USERS
    # =====================================================

    async def count_students(self, db, school_id):
        result = await db.execute(
            select(func.count(User.id)).where(
                User.school_id == school_id,
                User.role == UserRole.STUDENT,
            )
        )

        return result.scalar() or 0

    async def get_school(
        self,
        db,
        school_id,
    ):
        result = await db.execute(select(School).where(School.id == school_id))

        return result.scalar_one_or_none()

    async def count_teachers(self, db, school_id):
        result = await db.execute(
            select(func.count(User.id)).where(
                User.school_id == school_id,
                User.role == UserRole.TEACHER,
            )
        )

        return result.scalar() or 0

    async def count_parents(self, db, school_id):
        result = await db.execute(
            select(func.count(User.id)).where(
                User.school_id == school_id,
                User.role == UserRole.PARENT,
            )
        )

        return result.scalar() or 0

    # =====================================================
    # ACADEMICS
    # =====================================================

    async def count_classes(self, db, school_id):
        result = await db.execute(
            select(func.count(Class.id)).where(
                Class.school_id == school_id,
            )
        )

        return result.scalar() or 0

    async def count_subjects(self, db, school_id):
        result = await db.execute(
            select(func.count(Subject.id)).where(
                Subject.school_id == school_id,
            )
        )

        return result.scalar() or 0

    async def get_current_period(self, db, school_id):
        result = await db.execute(
            select(SchoolAcademicPeriod)
            .options(
                joinedload(SchoolAcademicPeriod.session),
                joinedload(SchoolAcademicPeriod.term),
            )
            .where(
                SchoolAcademicPeriod.school_id == school_id,
                SchoolAcademicPeriod.is_current.is_(True),
            )
            .order_by(SchoolAcademicPeriod.updated_at.desc())
            .limit(1)
        )

        return result.scalar_one_or_none()

    async def get_active_period(self, db, school_id):
        """Fetch the active school session and term in one query."""
        return await self.get_current_period(db, school_id)

    async def get_active_session(self, db, school_id):
        period = await self.get_active_period(db, school_id)
        return period.session if period else None

    async def get_active_term(self, db, school_id):
        period = await self.get_active_period(db, school_id)
        return period.term if period else None

    # =====================================================
    # ATTENDANCE
    # =====================================================

    async def attendance_summary(
        self,
        db,
        school_id,
    ):
        result = await db.execute(
            select(
                AttendanceRecord.status,
                func.count(AttendanceRecord.id),
            )
            .join(
                AttendanceSheet,
                AttendanceRecord.sheet_id == AttendanceSheet.id,
            )
            .where(
                AttendanceRecord.school_id == school_id,
                AttendanceSheet.attendance_date == date.today(),
            )
            .group_by(AttendanceRecord.status)
        )

        rows = result.all()

        summary = {
            "present": 0,
            "absent": 0,
            "late": 0,
        }

        for status, count in rows:
            summary[status.value.lower()] = count

        return summary

    # =====================================================
    # RESULTS
    # =====================================================

    async def count_result_batches(
        self,
        db,
        school_id,
    ):
        result = await db.execute(
            select(func.count(ResultBatch.id)).where(
                ResultBatch.school_id == school_id,
            )
        )

        return result.scalar() or 0

    async def count_approved_batches(
        self,
        db,
        school_id,
    ):
        result = await db.execute(
            select(func.count(ResultBatch.id)).where(
                ResultBatch.school_id == school_id,
                ResultBatch.status == "APPROVED",
            )
        )

        return result.scalar() or 0

    async def count_pending_batches(
        self,
        db,
        school_id,
    ):
        result = await db.execute(
            select(func.count(ResultBatch.id)).where(
                ResultBatch.school_id == school_id,
                ResultBatch.status.in_(
                    [
                        "DRAFT",
                        "SUBMITTED",
                        "REJECTED",
                    ]
                ),
            )
        )

        return result.scalar() or 0

    async def count_published_batches(
        self,
        db,
        school_id,
    ):
        result = await db.execute(
            select(func.count(ResultBatch.id)).where(
                ResultBatch.school_id == school_id,
                ResultBatch.status == "PUBLISHED",
            )
        )

        return result.scalar() or 0

    # =====================================================
    # RECENT USERS
    # =====================================================

    async def latest_students(
        self,
        db,
        school_id,
    ):
        result = await db.execute(
            select(User)
            .where(
                User.school_id == school_id,
                User.role == UserRole.STUDENT,
            )
            .order_by(User.created_at.desc())
            .limit(5)
        )

        return result.scalars().all()

    async def latest_teachers(
        self,
        db,
        school_id,
    ):
        result = await db.execute(
            select(User)
            .where(
                User.school_id == school_id,
                User.role == UserRole.TEACHER,
            )
            .order_by(User.created_at.desc())
            .limit(5)
        )

        return result.scalars().all()
