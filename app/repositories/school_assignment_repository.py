from uuid import UUID

from sqlalchemy import and_, delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.class_teacher import ClassTeacher
from app.models.classes import Class
from app.models.enrollment import StudentEnrollment
from app.models.teacher import TeacherProfile
from app.models.teacher_class_subject import TeacherClassSubject
from app.models.user import User, UserRole


class SchoolAssignmentRepository:
    # ==========================================================
    # SCHOOL USERS
    # ==========================================================

    async def get_school_students(
        self,
        db: AsyncSession,
        school_id: UUID,
    ):
        result = await db.execute(
            select(User)
            .where(
                and_(
                    User.school_id == school_id,
                    User.role == UserRole.STUDENT,
                    User.is_active.is_(True),
                )
            )
            .options(
                selectinload(User.credential),
                selectinload(User.student_profile),
                selectinload(
                    User.enrollments.and_(StudentEnrollment.is_current.is_(True))
                ).selectinload(StudentEnrollment.school_class),
            )
            .order_by(
                User.first_name,
                User.last_name,
            )
        )

        return result.scalars().all()

    async def get_school_teachers(
        self,
        db: AsyncSession,
        school_id: UUID,
    ):
        result = await db.execute(
            select(User)
            .where(
                and_(
                    User.school_id == school_id,
                    User.role == UserRole.TEACHER,
                    User.is_active.is_(True),
                )
            )
            .options(
                selectinload(User.credential),
                selectinload(User.class_assignments).selectinload(
                    ClassTeacher.school_class
                ),
            )
        )

        return result.scalars().all()

    # ==========================================================
    # STUDENTS NOT IN CURRENT CLASS (ACTIVE SESSION)
    # ==========================================================

    async def get_school_students_not_in_class(
        self,
        db: AsyncSession,
        school_id: UUID,
        class_id: UUID,
        session_id: UUID,
    ):
        stmt = select(User).where(
            and_(
                User.school_id == school_id,
                User.role == UserRole.STUDENT,
                User.is_active.is_(True),
                ~User.id.in_(
                    select(
                        StudentEnrollment.student_id,
                    ).where(
                        and_(
                            StudentEnrollment.class_id == class_id,
                            StudentEnrollment.session_id == session_id,
                            StudentEnrollment.is_current.is_(True),
                        )
                    )
                ),
            )
        )

        result = await db.execute(stmt)

        return result.scalars().all()

    # ==========================================================
    # TEACHERS NOT ASSIGNED TO CLASS
    # ==========================================================

    async def get_school_teachers_not_in_class(
        self,
        db: AsyncSession,
        school_id: UUID,
        class_id: UUID,
    ):
        stmt = select(User).where(
            and_(
                User.school_id == school_id,
                User.role == UserRole.TEACHER,
                User.is_active.is_(True),
                ~User.id.in_(
                    select(
                        TeacherClassSubject.teacher_id,
                    ).where(
                        TeacherClassSubject.class_id == class_id,
                    )
                ),
            )
        )

        result = await db.execute(stmt)

        return result.scalars().all()

    # ==========================================================
    # STUDENT ENROLLMENT
    # ==========================================================
    async def get_student_enrollment(
        self,
        db: AsyncSession,
        student_id: UUID,
        session_id: UUID,
    ):
        result = await db.execute(
            select(StudentEnrollment).where(
                StudentEnrollment.student_id == student_id,
                StudentEnrollment.session_id == session_id,
            ),
        )

        return result.scalar_one_or_none()

    async def get_unassigned_students(
        self,
        db: AsyncSession,
        school_id: UUID,
        session_id: UUID,
    ):
        enrolled_subquery = select(StudentEnrollment.student_id).where(
            StudentEnrollment.session_id == session_id,
            StudentEnrollment.is_current.is_(True),
        )

        result = await db.execute(
            select(User)
            .where(
                User.role == UserRole.STUDENT,
                User.school_id == school_id,
                User.is_active.is_(True),
                User.id.not_in(enrolled_subquery),
            )
            .order_by(
                User.first_name,
                User.last_name,
            ),
        )

        return result.scalars().all()

    async def assign_student(
        self,
        db: AsyncSession,
        *,
        student_id: UUID,
        class_id: UUID,
        session_id: UUID,
        school_id: UUID,
    ):
        enrollment = StudentEnrollment(
            school_id=school_id,
            student_id=student_id,
            class_id=class_id,
            session_id=session_id,
            is_current=True,
        )

        db.add(enrollment)

        await db.commit()

        return enrollment

    async def remove_student_from_class(
        self,
        db: AsyncSession,
        *,
        student_id: UUID,
        class_id: UUID,
        session_id: UUID,
        school_id: UUID | None = None,
    ):
        # Preserve the enrollment row for historical/audit purposes, but make
        # it non-current so it is excluded from class rosters and counts.
        conditions = [
            StudentEnrollment.student_id == student_id,
            StudentEnrollment.class_id == class_id,
            StudentEnrollment.session_id == session_id,
            StudentEnrollment.is_current.is_(True),
        ]
        if school_id is not None:
            conditions.append(StudentEnrollment.school_id == school_id)

        stmt = (
            update(StudentEnrollment)
            .where(and_(*conditions))
            .values(is_current=False)
        )

        result = await db.execute(stmt)

        # Caller commits together with result-row cleanup so class removal
        # and pending-result cleanup are one transaction.
        await db.flush()

        return (result.rowcount or 0) > 0

    # ==========================================================
    # CLASS STUDENTS
    # ==========================================================

    async def get_class_students(
        self,
        db: AsyncSession,
        class_id: UUID,
        session_id: UUID,
    ):
        result = await db.execute(
            select(User)
            .join(
                StudentEnrollment,
                StudentEnrollment.student_id == User.id,
            )
            .join(Class, Class.id == StudentEnrollment.class_id)
            .where(
                and_(
                    StudentEnrollment.class_id == class_id,
                    StudentEnrollment.session_id == session_id,
                    StudentEnrollment.is_current.is_(True),
                    StudentEnrollment.school_id == Class.school_id,
                    User.school_id == Class.school_id,
                    User.is_active.is_(True),
                )
            )
        )

        return result.scalars().all()

    # ==========================================================
    # CLASS TEACHERS
    # ==========================================================

    async def get_class_teachers(
        self,
        db: AsyncSession,
        class_id: UUID,
    ):
        result = await db.execute(
            select(User)
            .join(
                ClassTeacher,
                ClassTeacher.teacher_id == User.id,
            )
            .where(
                ClassTeacher.class_id == class_id,
                User.is_active.is_(True),
            )
        )

        return result.scalars().all()

    # ==========================================================
    # ASSIGN TEACHER TO CLASS SUBJECT
    # ==========================================================
    async def remove_teacher_from_class(
        self,
        db: AsyncSession,
        *,
        teacher_id: UUID,
        class_id: UUID,
    ):
        stmt = delete(ClassTeacher).where(
            ClassTeacher.teacher_id == teacher_id,
            ClassTeacher.class_id == class_id,
        )

        result = await db.execute(stmt)

        await db.commit()

        return result.rowcount > 0

    async def assign_teacher_to_class(
        self,
        db: AsyncSession,
        *,
        teacher_id: UUID,
        class_id: UUID,
        school_id: UUID,
    ):
        assignment = ClassTeacher(
            school_id=school_id,
            teacher_id=teacher_id,
            class_id=class_id,
        )

        db.add(assignment)

        await db.commit()

        await db.refresh(assignment)

        return assignment

    async def assign_teacher(
        self,
        db: AsyncSession,
        *,
        teacher_id: UUID,
        class_id: UUID,
        subject_id: UUID,
        school_id: UUID,
    ):
        assignment = TeacherClassSubject(
            school_id=school_id,
            teacher_id=teacher_id,
            class_id=class_id,
            subject_id=subject_id,
        )

        db.add(assignment)

        await db.commit()

        return assignment

    async def remove_teacher_assignment(
        self,
        db: AsyncSession,
        *,
        teacher_id: UUID,
        class_id: UUID,
        subject_id: UUID,
    ):
        stmt = delete(TeacherClassSubject).where(
            and_(
                TeacherClassSubject.teacher_id == teacher_id,
                TeacherClassSubject.class_id == class_id,
                TeacherClassSubject.subject_id == subject_id,
            )
        )

        result = await db.execute(stmt)

        await db.commit()

        return result.rowcount > 0

    async def get_class_assignments(
        self,
        db: AsyncSession,
        class_id: UUID,
    ):
        result = await db.execute(
            select(TeacherClassSubject)
            .options(
                selectinload(TeacherClassSubject.teacher).selectinload(
                    TeacherProfile.user
                ),
                selectinload(TeacherClassSubject.subject),
            )
            .where(
                TeacherClassSubject.class_id == class_id,
            )
        )

        return result.scalars().all()

    async def promote_students(
        self,
        db: AsyncSession,
        *,
        from_class_id: UUID,
        to_class_id: UUID,
        from_session_id: UUID,
        to_session_id: UUID,
    ):
        """Promote the active source roster using two bounded SELECTs.

        The previous implementation checked the target session once per
        student (N+1). We now fetch existing target-session IDs in one query,
        create all missing enrolments together, and retain the existing rule
        that a student already enrolled in the destination session is skipped.
        """
        result = await db.execute(
            select(StudentEnrollment).where(
                StudentEnrollment.class_id == from_class_id,
                StudentEnrollment.session_id == from_session_id,
                StudentEnrollment.is_current.is_(True),
            )
        )
        source_enrollments = list(result.scalars().all())
        if not source_enrollments:
            return 0

        student_ids = {enrollment.student_id for enrollment in source_enrollments}
        existing_result = await db.execute(
            select(StudentEnrollment.student_id).where(
                StudentEnrollment.student_id.in_(student_ids),
                StudentEnrollment.session_id == to_session_id,
            )
        )
        existing_student_ids = set(existing_result.scalars().all())

        new_enrollments = []
        for enrollment in source_enrollments:
            if enrollment.student_id in existing_student_ids:
                continue

            new_enrollments.append(
                StudentEnrollment(
                    school_id=enrollment.school_id,
                    student_id=enrollment.student_id,
                    class_id=to_class_id,
                    session_id=to_session_id,
                    is_current=True,
                )
            )
            enrollment.is_current = False

        if new_enrollments:
            db.add_all(new_enrollments)

        await db.commit()
        return len(new_enrollments)

    async def update_student_enrollment_class(
        self,
        db: AsyncSession,
        *,
        enrollment: StudentEnrollment,
        class_id: UUID,
    ):
        enrollment.class_id = class_id
        enrollment.is_current = True

        db.add(enrollment)

        return enrollment


school_assignment_repo = SchoolAssignmentRepository()
