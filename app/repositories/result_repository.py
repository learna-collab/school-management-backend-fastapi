from uuid import UUID

from sqlalchemy import and_, delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.class_teacher import ClassTeacher
from app.models.enrollment import StudentEnrollment
from app.models.result_approval import ResultApproval
from app.models.result_batch import ResultBatch
from app.models.result_record import ResultRecord
from app.models.result_summary import ResultSummary
from app.models.user import User


class ResultRepository:
    # =====================================================
    # WRITE OPERATIONS
    # =====================================================

    async def create_batch(
        self,
        db: AsyncSession,
        batch: ResultBatch,
    ) -> ResultBatch:
        db.add(batch)
        await db.flush()
        return batch

    async def create_records(
        self,
        db: AsyncSession,
        records: list[ResultRecord],
    ) -> list[ResultRecord]:
        db.add_all(records)
        await db.flush()
        return records

    async def create_summaries(
        self,
        db: AsyncSession,
        summaries: list[ResultSummary],
    ) -> list[ResultSummary]:
        db.add_all(summaries)
        await db.flush()
        return summaries

    async def create_approval_log(
        self,
        db: AsyncSession,
        approval: ResultApproval,
    ) -> ResultApproval:
        db.add(approval)
        await db.flush()
        return approval

    async def commit(
        self,
        db: AsyncSession,
    ):
        await db.commit()

    async def rollback(
        self,
        db: AsyncSession,
    ):
        await db.rollback()

    # =====================================================
    # BATCH
    # =====================================================

    async def get_batch(
        self,
        db: AsyncSession,
        batch_id: UUID,
        school_id: UUID,
    ) -> ResultBatch | None:
        result = await db.execute(
            select(ResultBatch).where(
                and_(
                    ResultBatch.id == batch_id,
                    ResultBatch.school_id == school_id,
                )
            )
        )

        return result.scalar_one_or_none()

    async def get_batch_with_records(
        self,
        db: AsyncSession,
        batch_id: UUID,
        school_id: UUID,
    ) -> ResultBatch | None:
        result = await db.execute(
            select(ResultBatch)
            .options(
                selectinload(ResultBatch.records).selectinload(ResultRecord.subject),
                selectinload(ResultBatch.summaries).selectinload(ResultSummary.student),
                selectinload(ResultBatch.approvals),
            )
            .where(
                and_(
                    ResultBatch.id == batch_id,
                    ResultBatch.school_id == school_id,
                )
            )
        )

        return result.scalar_one_or_none()

    async def get_class_batch(
        self,
        db: AsyncSession,
        school_id: UUID,
        class_id: UUID,
        session_id: UUID,
        term_id: UUID,
    ) -> ResultBatch | None:
        result = await db.execute(
            select(ResultBatch)
            .where(
                and_(
                    ResultBatch.school_id == school_id,
                    ResultBatch.class_id == class_id,
                    ResultBatch.session_id == session_id,
                    ResultBatch.term_id == term_id,
                )
            )
            .order_by(ResultBatch.created_at.desc())
        )

        return result.scalars().first()

    # =====================================================
    # RECORDS
    # =====================================================

    async def get_batch_records(
        self,
        db: AsyncSession,
        batch_id: UUID,
    ) -> list[ResultRecord]:
        result = await db.execute(
            select(ResultRecord)
            .options(
                selectinload(ResultRecord.subject),
                selectinload(ResultRecord.student),
            )
            .where(
                ResultRecord.batch_id == batch_id,
            )
        )

        return list(result.scalars().all())

    async def get_record(
        self,
        db: AsyncSession,
        record_id: UUID,
    ) -> ResultRecord | None:
        result = await db.execute(
            select(ResultRecord).where(ResultRecord.id == record_id)
        )

        return result.scalar_one_or_none()

    async def update_record(
        self,
        db: AsyncSession,
        record: ResultRecord,
    ) -> ResultRecord:
        db.add(record)
        await db.flush()

        return record

    # =====================================================
    # SUMMARYS
    # =====================================================

    async def get_batch_summaries(
        self,
        db: AsyncSession,
        batch_id: UUID,
    ) -> list[ResultSummary]:
        result = await db.execute(
            select(ResultSummary)
            .options(
                selectinload(ResultSummary.student),
            )
            .where(
                ResultSummary.batch_id == batch_id,
            )
            .order_by(ResultSummary.position.asc())
        )

        return list(result.scalars().all())

    async def get_student_summary(
        self,
        db: AsyncSession,
        batch_id: UUID,
        student_id: UUID,
    ) -> ResultSummary | None:
        result = await db.execute(
            select(ResultSummary)
            .options(selectinload(ResultSummary.student))
            .where(
                and_(
                    ResultSummary.batch_id == batch_id,
                    ResultSummary.student_id == student_id,
                )
            )
        )

        return result.scalar_one_or_none()

    # =====================================================
    # STUDENT REPORT CARD
    # =====================================================

    async def get_student_records(
        self,
        db: AsyncSession,
        batch_id: UUID,
        student_id: UUID,
    ) -> list[ResultRecord]:
        result = await db.execute(
            select(ResultRecord)
            .options(
                selectinload(ResultRecord.subject),
            )
            .where(
                and_(
                    ResultRecord.batch_id == batch_id,
                    ResultRecord.student_id == student_id,
                )
            )
            .order_by(ResultRecord.subject_id)
        )

        return list(result.scalars().all())

    async def get_student_batch(
        self,
        db: AsyncSession,
        school_id: UUID,
        student_id: UUID,
        session_id: UUID,
        term_id: UUID,
    ) -> ResultBatch | None:
        result = await db.execute(
            select(ResultBatch)
            .join(
                ResultSummary,
                ResultSummary.batch_id == ResultBatch.id,
            )
            .where(
                and_(
                    ResultBatch.school_id == school_id,
                    ResultBatch.session_id == session_id,
                    ResultBatch.term_id == term_id,
                    ResultBatch.status == "PUBLISHED",
                    ResultSummary.student_id == student_id,
                )
            )
            .order_by(ResultBatch.updated_at.desc(), ResultBatch.created_at.desc())
            .limit(1)
        )

        return result.scalar_one_or_none()

    # =====================================================
    # APPROVAL HISTORY
    # =====================================================

    async def get_approval_history(
        self,
        db: AsyncSession,
        batch_id: UUID,
    ) -> list[ResultApproval]:
        result = await db.execute(
            select(ResultApproval)
            .options(
                selectinload(ResultApproval.actor),
            )
            .where(
                ResultApproval.batch_id == batch_id,
            )
            .order_by(ResultApproval.action_at.desc())
        )

        return list(result.scalars().all())

    # =====================================================
    # STATUS
    # =====================================================

    async def save_batch(
        self,
        db: AsyncSession,
        batch: ResultBatch,
    ) -> ResultBatch:
        db.add(batch)
        await db.flush()

        return batch

    # =====================================================
    # EXISTENCE CHECKS
    # =====================================================
    async def get_teacher_editable_batch(
        self,
        db: AsyncSession,
        school_id,
        class_id,
        session_id,
        term_id,
    ):
        result = await db.execute(
            select(ResultBatch)
            .options(
                # ✅ records + nested subject/student
                selectinload(ResultBatch.records).selectinload(ResultRecord.student),
                selectinload(ResultBatch.records).selectinload(ResultRecord.subject),
                # 🔥 MISSING PIECE (this is your crash)
                selectinload(ResultBatch.summaries).selectinload(ResultSummary.student),
            )
            .where(
                ResultBatch.school_id == school_id,
                ResultBatch.class_id == class_id,
                ResultBatch.session_id == session_id,
                ResultBatch.term_id == term_id,
            )
            .order_by(ResultBatch.updated_at.desc(), ResultBatch.created_at.desc())
            .limit(1)
        )

        return result.scalars().first()

    async def result_exists(
        self,
        db: AsyncSession,
        school_id: UUID,
        class_id: UUID,
        session_id: UUID,
        term_id: UUID,
    ) -> ResultBatch | None:
        result = await db.execute(
            select(ResultBatch).where(
                and_(
                    ResultBatch.school_id == school_id,
                    ResultBatch.class_id == class_id,
                    ResultBatch.session_id == session_id,
                    ResultBatch.term_id == term_id,
                )
            )
        )

        return result.scalar_one_or_none()

    async def get_class_result_batch(
        self,
        db: AsyncSession,
        school_id: UUID,
        class_id: UUID,
        session_id: UUID,
        term_id: UUID,
    ):
        result = await db.execute(
            select(ResultBatch)
            .options(
                selectinload(ResultBatch.records).selectinload(ResultRecord.student),
                selectinload(ResultBatch.records).selectinload(ResultRecord.subject),
                selectinload(ResultBatch.summaries).selectinload(ResultSummary.student),
            )
            .where(
                and_(
                    ResultBatch.school_id == school_id,
                    ResultBatch.class_id == class_id,
                    ResultBatch.session_id == session_id,
                    ResultBatch.term_id == term_id,
                )
            )
            .order_by(ResultBatch.updated_at.desc(), ResultBatch.created_at.desc())
            .limit(1)
        )

        return result.scalars().first()

    async def get_student_published_result(
        self,
        db: AsyncSession,
        school_id: UUID,
        student_id: UUID,
        session_id: UUID,
        term_id: UUID,
    ):
        result = await db.execute(
            select(ResultBatch)
            .join(ResultSummary)
            .options(
                selectinload(ResultBatch.session),
                selectinload(ResultBatch.term),
                selectinload(ResultBatch.school_class),
                selectinload(ResultBatch.school),
                # The student mapper calculates de-duplicated class positions.
                # Load all batch records and their subjects up front so async
                # sessions never trigger an implicit lazy-load.
                selectinload(ResultBatch.records).selectinload(ResultRecord.subject),
            )
            .where(
                and_(
                    ResultBatch.school_id == school_id,
                    ResultBatch.session_id == session_id,
                    ResultBatch.term_id == term_id,
                    ResultBatch.status == "PUBLISHED",
                    ResultSummary.student_id == student_id,
                )
            )
        )

        batch = result.scalar_one_or_none()

        if batch is None:
            return None

        return {
            "batch": batch,
            "summary": await self.get_student_summary(
                db,
                batch.id,
                student_id,
            ),
            "records": await self.get_student_records(
                db,
                batch.id,
                student_id,
            ),
        }

    async def update_comment(
        self,
        db: AsyncSession,
        record: ResultRecord,
    ):
        db.add(record)
        await db.flush()
        return record

    async def delete_batch(
        self,
        db: AsyncSession,
        batch: ResultBatch,
    ):
        await db.delete(batch)
        await db.flush()

    async def get_batch_statistics(
        self,
        db: AsyncSession,
        batch_id: UUID,
    ):
        result = await db.execute(
            select(ResultSummary).where(ResultSummary.batch_id == batch_id)
        )

        return result.scalars().all()

    async def get_class_batches(
        self,
        db: AsyncSession,
        school_id: UUID,
        class_id: UUID,
    ):
        result = await db.execute(
            select(ResultBatch)
            .options(
                selectinload(ResultBatch.session),
                selectinload(ResultBatch.term),
                selectinload(ResultBatch.school_class),
            )
            .where(
                and_(
                    ResultBatch.school_id == school_id,
                    ResultBatch.class_id == class_id,
                )
            )
            .order_by(ResultBatch.updated_at.desc())
        )

        return result.scalars().all()

    async def get_student_result_in_batch(
        self,
        db: AsyncSession,
        batch_id: UUID,
        student_id: UUID,
    ):
        result = await db.execute(
            select(ResultRecord)
            .options(selectinload(ResultRecord.subject))
            .where(
                and_(
                    ResultRecord.batch_id == batch_id,
                    ResultRecord.student_id == student_id,
                )
            )
        )

        return result.scalars().all()

    async def save_summary(
        self,
        db: AsyncSession,
        summary: ResultSummary,
    ):
        db.add(summary)
        await db.flush()

        return summary

    async def save_record(
        self,
        db: AsyncSession,
        record: ResultRecord,
    ):
        db.add(record)
        await db.flush()

        return record

    async def update_batch(
        self,
        db: AsyncSession,
        batch: ResultBatch,
    ) -> ResultBatch:
        """Persist changes made to an existing result batch."""
        db.add(batch)
        await db.flush()

        return batch

    async def delete_batch_approvals(
        self,
        db: AsyncSession,
        batch_id: UUID,
    ):
        await db.execute(
            delete(ResultApproval)
            .where(ResultApproval.batch_id == batch_id)
            .execution_options(synchronize_session="fetch")
        )
        await db.flush()

    async def delete_batch_summaries(
        self,
        db: AsyncSession,
        batch_id: UUID,
    ):
        await db.execute(
            delete(ResultSummary)
            .where(ResultSummary.batch_id == batch_id)
            .execution_options(synchronize_session="fetch")
        )
        await db.flush()

    async def delete_batch_records(
        self,
        db: AsyncSession,
        batch_id: UUID,
    ):
        await db.execute(
            delete(ResultRecord)
            .where(ResultRecord.batch_id == batch_id)
            .execution_options(synchronize_session="fetch")
        )
        await db.flush()

    async def get_existing_record(
        self,
        db: AsyncSession,
        batch_id: UUID,
        student_id: UUID,
        subject_id: UUID,
    ):
        result = await db.execute(
            select(ResultRecord).where(
                and_(
                    ResultRecord.batch_id == batch_id,
                    ResultRecord.student_id == student_id,
                    ResultRecord.subject_id == subject_id,
                )
            )
        )

        return result.scalar_one_or_none()

    async def upsert_record(
        self,
        db: AsyncSession,
        *,
        batch_id: UUID,
        school_id: UUID,
        student_id: UUID,
        subject_id: UUID,
        ca_score: float,
        exam_score: float,
        total_score: float,
        grade: str,
        remark: str,
        teacher_comment: str | None,
        is_entered: bool = True,
        ca_entered: bool = True,
        exam_entered: bool = True,
    ):
        record = await self.get_existing_record(
            db=db,
            batch_id=batch_id,
            student_id=student_id,
            subject_id=subject_id,
        )

        if record:
            # A false entered flag means that component was not included in
            # this save. Preserve its last saved value instead of replacing it
            # with the request's empty/default score.
            if ca_entered:
                record.ca_score = ca_score
                record.ca_entered = True

            if exam_entered:
                record.exam_score = exam_score
                record.exam_entered = True

            if teacher_comment is not None:
                record.teacher_comment = teacher_comment

            record.is_entered = record.ca_entered and record.exam_entered
            record.total_score = (
                record.ca_score + record.exam_score if record.is_entered else 0
            )
            if not record.is_entered:
                record.grade = "—"
                record.remark = None

        else:
            record = ResultRecord(
                school_id=school_id,
                batch_id=batch_id,
                student_id=student_id,
                subject_id=subject_id,
                ca_score=ca_score if ca_entered else 0,
                exam_score=exam_score if exam_entered else 0,
                total_score=total_score if ca_entered and exam_entered else 0,
                grade=grade if ca_entered and exam_entered else "—",
                remark=remark if ca_entered and exam_entered else None,
                teacher_comment=teacher_comment,
                is_entered=ca_entered and exam_entered,
                ca_entered=ca_entered,
                exam_entered=exam_entered,
            )

            db.add(record)

        await db.flush()

        return record

    async def get_batch_details(
        self,
        db: AsyncSession,
        batch_id: UUID,
    ):
        result = await db.execute(
            select(ResultBatch)
            .options(
                # Batch creator / result-entry teacher
                selectinload(ResultBatch.creator),
                # Result records
                selectinload(ResultBatch.records).selectinload(ResultRecord.subject),
                selectinload(ResultBatch.records).selectinload(ResultRecord.student),
                # Summaries and students used by the result response mapper
                selectinload(ResultBatch.summaries).selectinload(ResultSummary.student),
                # Approval history
                selectinload(ResultBatch.approvals).selectinload(ResultApproval.actor),
            )
            .where(ResultBatch.id == batch_id)
        )

        return result.scalar_one_or_none()

    async def get_current_batch(
        self,
        db: AsyncSession,
        school_id: UUID,
        class_id: UUID,
        session_id: UUID,
        term_id: UUID,
    ):
        result = await db.execute(
            select(ResultBatch)
            .options(
                selectinload(ResultBatch.records).selectinload(ResultRecord.subject),
                selectinload(ResultBatch.records).selectinload(ResultRecord.student),
                selectinload(ResultBatch.summaries).selectinload(ResultSummary.student),
            )
            .where(
                and_(
                    ResultBatch.school_id == school_id,
                    ResultBatch.class_id == class_id,
                    ResultBatch.session_id == session_id,
                    ResultBatch.term_id == term_id,
                )
            )
            .order_by(ResultBatch.updated_at.desc(), ResultBatch.created_at.desc())
            .limit(1)
        )

        return result.scalars().first()

    async def get_school_batches(
        self,
        db: AsyncSession,
        school_id: UUID,
    ):
        result = await db.execute(
            select(ResultBatch)
            .options(
                selectinload(ResultBatch.school_class),
                selectinload(ResultBatch.session),
                selectinload(ResultBatch.term),
            )
            .where(ResultBatch.school_id == school_id)
            .order_by(ResultBatch.updated_at.desc())
        )

        return result.scalars().all()

    async def get_class_results(
        self,
        db: AsyncSession,
        school_id: UUID,
        class_id: UUID,
        session_id: UUID,
        term_id: UUID,
    ):
        result = await db.execute(
            select(ResultRecord)
            .join(ResultBatch, ResultRecord.batch_id == ResultBatch.id)
            .options(
                selectinload(ResultRecord.student),
                selectinload(ResultRecord.subject),
            )
            .where(
                and_(
                    ResultBatch.school_id == school_id,
                    ResultBatch.class_id == class_id,
                    ResultBatch.session_id == session_id,
                    ResultBatch.term_id == term_id,
                )
            )
            .order_by(
                ResultRecord.student_id,
                ResultRecord.subject_id,
            )
        )

        return list(result.scalars().all())

    async def get_batch_report_meta(
        self,
        db: AsyncSession,
        batch_id: UUID,
    ):
        batch = await self.get_batch_details(
            db=db,
            batch_id=batch_id,
        )

        if not batch:
            return None

        # =====================================================
        # CLASS TEACHER ASSIGNED TO THIS CLASS
        # =====================================================
        # The report card must display the teacher assigned to the class,
        # not necessarily the teacher who happened to enter the result batch.
        # Keep the batch creator as a compatibility fallback for legacy
        # classes that do not have a ClassTeacher assignment yet.

        class_teacher_result = await db.execute(
            select(User)
            .join(ClassTeacher, ClassTeacher.teacher_id == User.id)
            .where(
                ClassTeacher.class_id == batch.class_id,
                ClassTeacher.school_id == batch.school_id,
                User.school_id == batch.school_id,
                User.is_active.is_(True),
            )
            .order_by(
                ClassTeacher.created_at.asc(),
                User.first_name.asc(),
                User.last_name.asc(),
            )
            .limit(1)
        )
        class_teacher = class_teacher_result.scalar_one_or_none() or batch.creator

        # =====================================================
        # PRINCIPAL / SCHOOL ADMIN
        # =====================================================

        principal_result = await db.execute(
            select(User)
            .where(
                User.school_id == batch.school_id,
                User.role == "SCHOOL_ADMIN",
            )
            .order_by(User.created_at.asc())
        )

        principal = principal_result.scalar_one_or_none()

        # =====================================================
        # CLASS STATISTICS
        # =====================================================

        active_roster_ids = select(StudentEnrollment.student_id).join(
            User, User.id == StudentEnrollment.student_id
        ).where(
            StudentEnrollment.class_id == batch.class_id,
            StudentEnrollment.session_id == batch.session_id,
            User.is_active.is_(True),
            User.school_id == batch.school_id,
        )
        stats_result = await db.execute(
            select(
                func.count(ResultSummary.id),
                func.max(ResultSummary.average_score),
                func.min(ResultSummary.average_score),
                func.avg(ResultSummary.average_score),
            ).where(
                ResultSummary.batch_id == batch_id,
                ResultSummary.student_id.in_(active_roster_ids),
            )
        )

        total_students, highest, lowest, class_average = stats_result.one()

        return {
            "batch": batch,
            "class_teacher": class_teacher,
            "principal": principal,
            "total_students": total_students or 0,
            "highest_average": float(highest or 0),
            "lowest_average": float(lowest or 0),
            "class_average": round(float(class_average or 0), 2),
        }


result_repository = ResultRepository()
