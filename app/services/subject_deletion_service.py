"""Transactional, school-scoped deletion of a subject and its dependants.

Deleting a school Subject intentionally removes the academic data that is
specific to that subject (CBT exams/attempts/questions/answers and result
records), plus class and teacher assignments. Shared curriculum templates are
never deleted. Result summaries are recalculated so remaining subjects stay
consistent in published and editable reports.
"""

from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.cbt_answer import CBTAnswer
from app.models.cbt_attempt import CBTAttempt
from app.models.cbt_exam import CBTExam
from app.models.cbt_question import CBTQuestion
from app.models.cbt_question_option import CBTQuestionOption
from app.models.class_subject import ClassSubject
from app.models.result_record import ResultRecord
from app.models.subject import Subject
from app.models.teacher_class_subject import TeacherClassSubject


class SubjectDeletionService:
    async def delete_subject(
        self,
        db: AsyncSession,
        school_id: UUID,
        subject_id: UUID,
    ) -> dict:
        """Delete a school subject and all school-scoped dependent records.

        All changes run in one transaction. Any failure rolls back the entire
        deletion, including summary recalculations.
        """
        subject_result = await db.execute(
            select(Subject)
            .where(
                Subject.id == subject_id,
                Subject.school_id == school_id,
            )
            .with_for_update()
        )
        subject = subject_result.scalar_one_or_none()
        if subject is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Subject not found.",
            )

        try:
            # Capture affected result batches before removing the subject rows.
            batch_result = await db.execute(
                select(ResultRecord.batch_id)
                .where(
                    ResultRecord.subject_id == subject.id,
                    ResultRecord.school_id == school_id,
                )
                .distinct()
            )
            affected_batch_ids = list(batch_result.scalars().all())

            exam_ids = select(CBTExam.id).where(
                CBTExam.subject_id == subject.id,
                CBTExam.school_id == school_id,
            )
            question_ids = select(CBTQuestion.id).where(
                CBTQuestion.exam_id.in_(exam_ids)
            )
            attempt_ids = select(CBTAttempt.id).where(
                CBTAttempt.exam_id.in_(exam_ids)
            )

            exam_count = int(
                await db.scalar(select(func.count()).select_from(exam_ids.subquery()))
                or 0
            )
            question_count = int(
                await db.scalar(select(func.count()).select_from(question_ids.subquery()))
                or 0
            )
            attempt_count = int(
                await db.scalar(select(func.count()).select_from(attempt_ids.subquery()))
                or 0
            )
            option_count = int(
                await db.scalar(
                    select(func.count(CBTQuestionOption.id)).where(
                        CBTQuestionOption.question_id.in_(question_ids)
                    )
                )
                or 0
            )
            answer_filter = (
                CBTAnswer.attempt_id.in_(attempt_ids)
                | CBTAnswer.question_id.in_(question_ids)
            )
            answer_count = int(
                await db.scalar(
                    select(func.count(CBTAnswer.id)).where(answer_filter)
                )
                or 0
            )
            result_record_count = int(
                await db.scalar(
                    select(func.count(ResultRecord.id)).where(
                        ResultRecord.subject_id == subject.id,
                        ResultRecord.school_id == school_id,
                    )
                )
                or 0
            )
            class_assignment_count = int(
                await db.scalar(
                    select(func.count(ClassSubject.id)).where(
                        ClassSubject.subject_id == subject.id,
                        ClassSubject.school_id == school_id,
                    )
                )
                or 0
            )
            teacher_assignment_count = int(
                await db.scalar(
                    select(func.count(TeacherClassSubject.id)).where(
                        TeacherClassSubject.subject_id == subject.id,
                        TeacherClassSubject.school_id == school_id,
                    )
                )
                or 0
            )

            # ResultRecord.subject_id has no ON DELETE CASCADE constraint, so
            # explicitly remove those rows before deleting the Subject.
            await db.execute(
                delete(ResultRecord).where(
                    ResultRecord.subject_id == subject.id,
                    ResultRecord.school_id == school_id,
                )
            )
            await db.flush()

            # ResultSummary is batch/student-level rather than subject-level.
            # Recompute totals, averages, pass/fail counts and positions from
            # the remaining records instead of deleting the whole batch.
            if affected_batch_ids:
                from app.services.result_service import ResultService

                result_service = ResultService()
                for batch_id in affected_batch_ids:
                    await result_service._recalculate_batch(
                        db=db,
                        batch_id=batch_id,
                        school_id=school_id,
                    )

            # Explicitly remove the complete CBT dependency tree in FK-safe
            # order. This does not depend on ON DELETE CASCADE being present in
            # an older production database schema.
            await db.execute(delete(CBTAnswer).where(answer_filter))
            await db.execute(
                delete(CBTQuestionOption).where(
                    CBTQuestionOption.question_id.in_(question_ids)
                )
            )
            await db.execute(
                delete(CBTAttempt).where(CBTAttempt.id.in_(attempt_ids))
            )
            await db.execute(
                delete(CBTQuestion).where(CBTQuestion.id.in_(question_ids))
            )
            await db.execute(delete(CBTExam).where(CBTExam.id.in_(exam_ids)))

            # Remove both class curriculum links and teacher-specific links.
            await db.execute(
                delete(TeacherClassSubject).where(
                    TeacherClassSubject.subject_id == subject.id,
                    TeacherClassSubject.school_id == school_id,
                )
            )
            await db.execute(
                delete(ClassSubject).where(
                    ClassSubject.subject_id == subject.id,
                    ClassSubject.school_id == school_id,
                )
            )

            # Only delete the school's Subject row. Its shared SubjectTemplate
            # is intentionally retained for other schools and future setup.
            await db.execute(
                delete(Subject).where(
                    Subject.id == subject.id,
                    Subject.school_id == school_id,
                )
            )
            await db.flush()
            await db.commit()

            return {
                "message": "Subject and all related school records deleted successfully.",
                "deleted": {
                    "subject": 1,
                    "cbt_exams": exam_count,
                    "cbt_questions": question_count,
                    "cbt_options": option_count,
                    "cbt_attempts": attempt_count,
                    "cbt_answers": answer_count,
                    "result_records": result_record_count,
                    "class_assignments": class_assignment_count,
                    "teacher_assignments": teacher_assignment_count,
                },
                "recalculated_result_batches": len(affected_batch_ids),
            }
        except HTTPException:
            await db.rollback()
            raise
        except Exception as exc:
            await db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "Subject deletion was rolled back because a related record "
                    "could not be removed safely. No partial deletion was saved."
                ),
            ) from exc


subject_deletion_service = SubjectDeletionService()
