from collections import defaultdict
from datetime import UTC, datetime

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.mappers.result_mapper import ResultMapper
from app.models.result_approval import ResultApproval
from app.models.result_batch import ResultBatch
from app.models.result_record import ResultRecord
from app.models.result_summary import ResultSummary
from app.models.school import School
from app.models.user import User
from app.repositories.dashboard_repository import DashboardRepository
from app.repositories.result_repository import result_repository
from app.repositories.teacher_assignment_repository import (
    teacher_assignment_repository,
)
from app.schemas.result_responses import (
    ClassResultResponse,
    ResultBatchStatusResponse,
    ResultSubmissionResponse,
    StudentResultApiResponse,
)
from app.schemas.result_schema import ResultStatusResponse


class ResultService:
    def __init__(self):
        self.repo = result_repository
        self.assignment_repo = teacher_assignment_repository
        self.period_repo = DashboardRepository()

    async def _get_current_roster_student_ids(
        self, db, class_id, session_id, term_id
    ) -> set:
        """Return active students currently attached to this class/session."""
        class_students = await self.assignment_repo.get_students_by_class(
            db=db,
            class_id=class_id,
            session_id=session_id,
            term_id=term_id,
        )
        return {student.user_id for student in class_students}

    async def _map_current_class_result(self, db, batch):
        """Map the active roster and only subjects configured for this class.

        Result batches may contain legacy rows created before Academic Setup
        became the source of truth, or rows left behind after subjects were
        removed from a class. Those rows must not become columns in the live
        teacher/school-admin result sheet or affect its calculations.

        ClassSubject is authoritative whenever the class has configured
        subjects. For legacy classes with no ClassSubject mappings, preserve
        the existing result behaviour.
        """
        visible_student_ids = await self._get_current_roster_student_ids(
            db, batch.class_id, batch.session_id, batch.term_id
        )

        class_subject_assignments = await self.assignment_repo.get_class_subjects(
            db,
            batch.class_id,
        )
        configured_subject_ids = {
            assignment.subject_id
            for assignment in class_subject_assignments
            if assignment.subject is not None
            and assignment.subject.school_id == batch.school_id
        }

        if configured_subject_ids:
            # Filter the loaded relationship in memory. This affects only the
            # response/calculation for this request; it does not delete or
            # rewrite historical ResultRecord rows in the database.
            batch.records = [
                record
                for record in (batch.records or [])
                if record.subject_id in configured_subject_ids
            ]

        return ResultMapper.class_result(
            batch,
            visible_student_ids=visible_student_ids,
        )

    RESULT_SCORE_RATIOS = {
        "60:40": (60.0, 40.0),  # Exam:CA — current application default
        "50:50": (50.0, 50.0),
        "70:30": (70.0, 30.0),
    }

    @classmethod
    def _normalise_score_ratio(cls, value: str | None) -> str:
        return value if value in cls.RESULT_SCORE_RATIOS else "60:40"

    @classmethod
    def _score_limits(cls, ratio: str | None) -> tuple[float, float]:
        exam_max, ca_max = cls.RESULT_SCORE_RATIOS[cls._normalise_score_ratio(ratio)]
        return ca_max, exam_max

    @staticmethod
    def _validate_score_payload(payload, ca_max: float, exam_max: float) -> None:
        for student in payload.students:
            for score in student.scores:
                if float(score.ca_score or 0) > ca_max:
                    raise HTTPException(
                        status_code=422,
                        detail=(
                            f"CA score cannot exceed {ca_max:g} for the school's "
                            f"current result allocation (Exam:CA)."
                        ),
                    )
                if float(score.exam_score or 0) > exam_max:
                    raise HTTPException(
                        status_code=422,
                        detail=(
                            f"Examination score cannot exceed {exam_max:g} for the school's "
                            f"current result allocation (Exam:CA)."
                        ),
                    )

    async def get_score_settings(
        self,
        db,
        school_id,
        class_id=None,
        session_id=None,
        term_id=None,
    ):
        result = await db.execute(select(School).where(School.id == school_id))
        school = result.scalar_one_or_none()
        if school is None:
            raise HTTPException(status_code=404, detail="School not found.")

        ratio = self._normalise_score_ratio(getattr(school, "result_score_ratio", None))
        if class_id is not None:
            if session_id is None or term_id is None:
                active_period = await self.period_repo.get_active_period(db, school_id)
                if session_id is None:
                    session_id = active_period.session_id if active_period is not None else None
                if term_id is None:
                    term_id = active_period.term_id if active_period is not None else None
            if session_id is not None and term_id is not None:
                existing_batch_result = await db.execute(
                    select(ResultBatch.score_ratio)
                    .where(
                        ResultBatch.school_id == school_id,
                        ResultBatch.class_id == class_id,
                        ResultBatch.session_id == session_id,
                        ResultBatch.term_id == term_id,
                    )
                    .order_by(ResultBatch.updated_at.desc(), ResultBatch.created_at.desc())
                    .limit(1)
                )
                existing_ratio = existing_batch_result.scalar_one_or_none()
                if existing_ratio:
                    # Existing batches retain their original allocation even if
                    # the school changes its preference for future batches.
                    ratio = self._normalise_score_ratio(existing_ratio)

        ca_max, exam_max = self._score_limits(ratio)
        return {
            "result_score_ratio": ratio,
            "ca_max_score": ca_max,
            "exam_max_score": exam_max,
            "ca_assessment_max_score": round(ca_max / 2, 2),
        }

    def calculate_grade(
        self,
        score: float,
    ) -> tuple[str, str]:
        if score >= 70:
            return "A", "Excellent"

        if score >= 60:
            return "B", "Very Good"

        if score >= 50:
            return "C", "Good"

        if score >= 45:
            return "D", "Fair"

        if score >= 40:
            return "E", "Pass"

        return "F", "Fail"

    async def _get_current_class_subject_ids(self, db, teacher, class_id):
        """Return the subject IDs defined by the class's current curriculum.

        Academic Setup's ClassSubject mappings take precedence over legacy
        teacher-specific assignments. This mirrors the teacher subject list
        endpoint and prevents stale assignments from being submitted as extra
        result columns. For older classes without ClassSubject mappings, keep
        the teacher-assignment fallback for backward compatibility.
        """
        class_assignments = await self.assignment_repo.get_class_subjects(
            db,
            class_id,
        )

        source_assignments = class_assignments
        if not source_assignments:
            source_assignments = await self.assignment_repo.get_teacher_subjects(
                db,
                teacher.id,
                class_id,
            )

        unique_subject_ids = {}
        for assignment in source_assignments:
            subject = getattr(assignment, "subject", None)
            if subject is None or subject.school_id != teacher.school_id:
                continue

            name = (getattr(subject, "name", None) or "").strip()
            if not name:
                template_subject = getattr(subject, "template_subject", None)
                name = (getattr(template_subject, "name", None) or "").strip()
            if not name:
                code = (getattr(subject, "code", None) or "").strip()
                name = f"Subject ({code})" if code else f"Subject ({subject.id})"

            normalized_name = " ".join(name.casefold().split())
            key = normalized_name or f"subject-id:{subject.id}"
            # Query order is deterministic; the same first subject ID is
            # preferred by TeacherService.get_subjects for duplicate names.
            unique_subject_ids.setdefault(key, subject.id)

        return set(unique_subject_ids.values())

    async def _validate_payload_subjects(self, db, payload, teacher):
        allowed_subject_ids = await self._get_current_class_subject_ids(
            db,
            teacher,
            payload.class_id,
        )
        if not allowed_subject_ids:
            # Retain existing behavior for an unconfigured legacy class. The
            # teacher subject API also returns an empty list in this case.
            return

        submitted_subject_ids = {
            score.subject_id
            for student in payload.students
            for score in student.scores
        }
        invalid_subject_ids = submitted_subject_ids - allowed_subject_ids
        if invalid_subject_ids:
            raise HTTPException(
                status_code=409,
                detail=(
                    "This result contains subjects that are not in the class's "
                    "current Academic Setup. Reload the result page and enter "
                    "scores only for the configured class subjects."
                ),
            )

    async def _save_batch(
        self,
        db,
        payload,
        teacher,
        status: str,
        existing_batch: ResultBatch | None = None,
    ):
        await self._validate_payload_subjects(db, payload, teacher)
        school_result = await db.execute(
            select(School).where(School.id == teacher.school_id)
        )
        school = school_result.scalar_one_or_none()
        if school is None:
            raise HTTPException(status_code=404, detail="School not found.")
        configured_ratio = self._normalise_score_ratio(
            getattr(school, "result_score_ratio", None)
        )
        batch = existing_batch

        if batch is None:
            active_period = await self.period_repo.get_active_period(
                db,
                teacher.school_id,
            )
            active_session = active_period.session if active_period else None
            active_term = active_period.term if active_period else None

            if active_session is None or active_term is None:
                raise HTTPException(
                    status_code=400,
                    detail="An active academic session and term are required before saving results.",
                )

            batch = await self.repo.get_current_batch(
                db=db,
                school_id=teacher.school_id,
                class_id=payload.class_id,
                session_id=active_session.id,
                term_id=active_term.id,
            )

        elif (
            batch.school_id != teacher.school_id
            or batch.class_id != payload.class_id
        ):
            raise HTTPException(
                status_code=400,
                detail="The result batch does not match the selected class.",
            )

        created = batch is None
        # Existing batches keep the allocation they were created with. New
        # batches snapshot the current school preference.
        effective_ratio = self._normalise_score_ratio(
            getattr(batch, "score_ratio", None) if batch is not None else configured_ratio
        )
        ca_max, exam_max = self._score_limits(effective_ratio)
        self._validate_score_payload(payload, ca_max, exam_max)

        if created:
            batch = ResultBatch(
                school_id=teacher.school_id,
                class_id=payload.class_id,
                session_id=active_session.id,
                term_id=active_term.id,
                created_by=teacher.id,
                status=status,
                score_ratio=effective_ratio,
            )

            await self.repo.create_batch(
                db,
                batch,
            )

        else:
            if batch.status not in (
                "DRAFT",
                "SUBMITTED",
                "REJECTED",
            ):
                raise HTTPException(
                    status_code=400,
                    detail="Results can no longer be edited.",
                )

            batch.status = status

            await self.repo.save_batch(
                db,
                batch,
            )

        # Never allow a stale teacher tab to reinsert a student who has since
        # been deleted or removed from this class. The live roster is checked
        # again on every save, not only when the result grid was first opened.
        current_roster_ids = await self._get_current_roster_student_ids(
            db, batch.class_id, batch.session_id, batch.term_id
        )
        submitted_student_ids = {student.student_id for student in payload.students}
        invalid_student_ids = submitted_student_ids - current_roster_ids
        if invalid_student_ids:
            raise HTTPException(
                status_code=409,
                detail=(
                    "This result includes student(s) who are no longer active in "
                    "the selected class. Reload the result page and save again."
                ),
            )

        # Load this batch's existing records once, then reconcile the complete
        # student/subject grid in memory. The previous implementation performed
        # one SELECT and one flush for every student-subject pair; larger classes
        # could therefore require hundreds of serial database round trips for a
        # single Update Draft action.
        existing_records = await self.repo.get_batch_records(db, batch.id)
        records_by_key = {
            (record.student_id, record.subject_id): record
            for record in existing_records
        }
        new_records: list[ResultRecord] = []

        for student in payload.students:
            for score in student.scores:
                key = (student.student_id, score.subject_id)
                record = records_by_key.get(key)

                if record is None:
                    record = ResultRecord(
                        school_id=teacher.school_id,
                        batch_id=batch.id,
                        student_id=student.student_id,
                        subject_id=score.subject_id,
                        ca_score=score.ca_score if score.ca_entered else 0,
                        exam_score=score.exam_score if score.exam_entered else 0,
                        total_score=0,
                        grade="—",
                        remark=None,
                        teacher_comment=score.teacher_comment,
                        is_entered=False,
                        ca_entered=bool(score.ca_entered),
                        exam_entered=bool(score.exam_entered),
                    )
                    new_records.append(record)
                    records_by_key[key] = record
                else:
                    # Preserve any component not included in this save. This is
                    # important when CA and examination scores are saved in
                    # separate sessions or when an older client submits a
                    # partial record.
                    if score.ca_entered:
                        record.ca_score = score.ca_score
                        record.ca_entered = True
                    if score.exam_entered:
                        record.exam_score = score.exam_score
                        record.exam_entered = True
                    if score.teacher_comment is not None:
                        record.teacher_comment = score.teacher_comment

                record.is_entered = bool(record.ca_entered and record.exam_entered)
                if record.is_entered:
                    merged_total = round(float(record.ca_score or 0) + float(record.exam_score or 0), 2)
                    merged_grade, merged_remark = self.calculate_grade(merged_total)
                    record.total_score = merged_total
                    record.grade = merged_grade
                    record.remark = merged_remark
                else:
                    record.total_score = 0
                    record.grade = "—"
                    record.remark = None

        if new_records:
            db.add_all(new_records)
        # Flush all new and modified result rows together rather than flushing
        # once per individual cell. The enclosing save_draft/update_results
        # transaction commits the whole batch atomically.
        await db.flush()

        await self._recalculate_batch(
            db=db,
            batch_id=batch.id,
            school_id=teacher.school_id,
        )

        action = (
            "CREATED"
            if created
            else ("SUBMITTED" if status == "SUBMITTED" else "DRAFT_UPDATED")
        )

        await self.repo.create_approval_log(
            db,
            ResultApproval(
                school_id=teacher.school_id,
                batch_id=batch.id,
                action_by=teacher.id,
                action=action,
                action_at=datetime.now(UTC),
            ),
        )

        return batch, created

    async def _recalculate_batch(
        self,
        db,
        batch_id,
        school_id,
    ):
        batch = await self.repo.get_batch_with_records(
            db=db,
            batch_id=batch_id,
            school_id=school_id,
        )

        if not batch:
            return

        # Recalculate only the live roster. Historical records for students
        # who have left the class stay stored, but must not affect current
        # class totals, averages, positions, or completion statistics.
        class_students = await self.assignment_repo.get_students_by_class(
            db=db,
            class_id=batch.class_id,
            session_id=batch.session_id,
            term_id=batch.term_id,
        )
        active_student_ids = {student.user_id for student in class_students}

        totals = defaultdict(float)
        subject_count = defaultdict(int)
        passed = defaultdict(int)
        failed = defaultdict(int)

        # Ignore duplicate legacy Subject IDs with the same visible name when
        # calculating totals, averages, and class positions. Keep the original
        # rows in storage so historical references remain intact.
        records_by_student = defaultdict(list)
        for record in batch.records:
            if record.student_id in active_student_ids:
                records_by_student[record.student_id].append(record)

        unique_record_ids = {
            record.id
            for student_records in records_by_student.values()
            for record in ResultMapper._unique_subject_records(student_records)
        }

        for record in batch.records:
            if record.student_id not in active_student_ids:
                continue
            if record.id not in unique_record_ids:
                continue

            if not (record.ca_entered and record.exam_entered):
                record.is_entered = False
                record.total_score = 0
                record.grade = "—"
                record.remark = None
                continue
            record.is_entered = True

            total = round(float(record.ca_score or 0) + float(record.exam_score or 0), 2)

            grade, remark = self.calculate_grade(total)

            record.total_score = total
            record.grade = grade
            record.remark = remark

            totals[record.student_id] += total
            subject_count[record.student_id] += 1

            if grade == "F":
                failed[record.student_id] += 1
            else:
                passed[record.student_id] += 1

        positions = self.generate_positions(totals)

        all_summaries = {summary.student_id: summary for summary in batch.summaries}
        summaries = {
            student_id: all_summaries[student_id]
            for student_id in active_student_ids
            if student_id in all_summaries
        }

        # Keep every currently enrolled student visible in the editable result
        # workspace, even when no assessment has been entered for them yet.
        new_summaries: list[ResultSummary] = []
        for student_profile in class_students:
            student_id = student_profile.user_id
            if student_id not in summaries:
                summary = ResultSummary(
                    school_id=batch.school_id,
                    batch_id=batch.id,
                    student_id=student_id,
                    total_score=0,
                    average_score=0,
                    subjects_offered=0,
                    passed_subjects=0,
                    failed_subjects=0,
                    position=None,
                )
                summaries[student_id] = summary
                new_summaries.append(summary)

        for student_id, summary in summaries.items():
            if student_id not in totals:
                summary.total_score = 0
                summary.average_score = 0
                summary.subjects_offered = 0
                summary.passed_subjects = 0
                summary.failed_subjects = 0
                summary.position = None

        for student_id in totals:
            average = round(
                totals[student_id] / subject_count[student_id],
                2,
            )

            if student_id in summaries:
                summary = summaries[student_id]
            else:
                summary = ResultSummary(
                    school_id=batch.school_id,
                    batch_id=batch.id,
                    student_id=student_id,
                )
                summaries[student_id] = summary
                new_summaries.append(summary)

            summary.total_score = totals[student_id]
            summary.average_score = average
            summary.subjects_offered = subject_count[student_id]
            summary.passed_subjects = passed[student_id]
            summary.failed_subjects = failed[student_id]
            summary.position = positions[student_id]

        if new_summaries:
            db.add_all(new_summaries)
        # Summaries are persisted in one flush for the same reason as result
        # records: larger class grids must not cause a serial flush per student.
        await db.flush()

    def generate_positions(
        self,
        student_totals: dict,
    ):
        sorted_students = sorted(
            student_totals.items(),
            key=lambda x: x[1],
            reverse=True,
        )

        positions = {}

        current_position = 0
        previous_score = None

        for index, (student_id, score) in enumerate(
            sorted_students,
            start=1,
        ):
            if score != previous_score:
                current_position = index

            positions[student_id] = current_position

            previous_score = score

        return positions

    async def submit_results(
        self,
        db,
        payload,
        teacher,
    ):
        can_manage = await self.assignment_repo.teacher_can_manage_class(
            db,
            teacher.id,
            payload.class_id,
        )

        if not can_manage:
            raise HTTPException(
                status_code=403,
                detail="You are not assigned to this class.",
            )

        committed = False

        try:
            batch, created = await self._save_batch(
                db=db,
                payload=payload,
                teacher=teacher,
                status="SUBMITTED",
            )

            await self.repo.commit(db)

            committed = True

            return {
                "batch_id": batch.id,
                "created": created,
                "status": batch.status,
                "total_students": len(payload.students),
                "total_records": sum(
                    len(student.scores) for student in payload.students
                ),
                "message": (
                    "Results submitted successfully."
                    if created
                    else "Results updated successfully."
                ),
            }

        finally:
            if not committed:
                await self.repo.rollback(db)

    async def get_editable_batch(
        self,
        db,
        teacher: User,
        class_id,
    ):
        can_manage = await self.assignment_repo.teacher_has_class_access(
            db,
            teacher.id,
            class_id,
        )
        print(can_manage)

        if not can_manage:
            raise HTTPException(
                status_code=403,
                detail="You are not assigned to this class.",
            )

        active_period = await self.period_repo.get_active_period(
            db,
            teacher.school_id,
        )
        session = active_period.session if active_period else None
        term = active_period.term if active_period else None

        batch = await self.repo.get_teacher_editable_batch(
            db=db,
            school_id=teacher.school_id,
            class_id=class_id,
            session_id=session.id,
            term_id=term.id,
        )

        if batch is None:
            raise HTTPException(
                status_code=404,
                detail="No result batch found.",
            )

        if batch.status not in ("DRAFT", "REJECTED", "SUBMITTED"):
            raise HTTPException(
                status_code=400,
                detail="This batch cannot be edited.",
            )

        return await self._map_current_class_result(db, batch)

    async def resubmit_batch(
        self,
        db,
        batch_id,
        teacher: User,
    ):
        batch = await self.repo.get_batch(
            db,
            batch_id,
            teacher.school_id,
        )

        if batch is None:
            raise HTTPException(
                status_code=404,
                detail="Batch not found.",
            )

        if batch.status != "REJECTED":
            raise HTTPException(
                status_code=400,
                detail="Only rejected batches can be resubmitted.",
            )

        can_manage = await self.assignment_repo.teacher_has_class_access(
            db,
            teacher.id,
            batch.class_id,
        )

        if not can_manage:
            raise HTTPException(
                status_code=403,
                detail="You cannot manage this class.",
            )

        committed = False

        try:
            batch.status = "SUBMITTED"
            batch.requires_review = False

            await self.repo.save_batch(
                db,
                batch,
            )

            await self.repo.create_approval_log(
                db,
                ResultApproval(
                    school_id=teacher.school_id,
                    batch_id=batch.id,
                    action_by=teacher.id,
                    action="RESUBMITTED",
                    action_at=datetime.now(UTC),
                ),
            )

            await self.repo.commit(db)

            committed = True

            return {
                "message": "Results resubmitted successfully.",
                "status": batch.status,
            }

        finally:
            if not committed:
                await self.repo.rollback(db)

    async def get_result_status(
        self,
        db,
        teacher: User,
        class_id,
    ):
        can_manage = await self.assignment_repo.teacher_can_manage_class(
            db,
            teacher.id,
            class_id,
        )

        if not can_manage:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You are not assigned to this class.",
            )
        active_period = await self.period_repo.get_active_period(db, teacher.school_id)
        active_session = active_period.session if active_period else None
        active_term = active_period.term if active_period else None

        batch = await self.repo.get_class_result_batch(
            db=db,
            school_id=teacher.school_id,
            class_id=class_id,
            session_id=active_session.id,
            term_id=active_term.id,
        )

        if not batch:
            return ResultStatusResponse(
                exists=False,
            )

        return ResultStatusResponse(
            exists=True,
            editable=batch.status in ["DRAFT", "REJECTED"],
            status=batch.status,
            batch_id=batch.id,
        )

    async def save_draft(
        self,
        db,
        payload,
        teacher,
    ):
        can_manage = await self.assignment_repo.teacher_can_manage_class(
            db,
            teacher.id,
            payload.class_id,
        )

        if not can_manage:
            raise HTTPException(
                status_code=403,
                detail="You are not assigned to this class.",
            )

        committed = False

        try:
            batch, created = await self._save_batch(
                db=db,
                payload=payload,
                teacher=teacher,
                status="DRAFT",
            )

            await self.repo.commit(db)

            committed = True

            return {
                "batch_id": batch.id,
                "created": created,
                "status": batch.status,
                "message": (
                    "Draft saved successfully."
                    if created
                    else "Draft updated successfully."
                ),
            }

        finally:
            if not committed:
                await self.repo.rollback(db)

    async def get_current_batch(
        self,
        db,
        class_id,
        school_id,
    ):
        active_period = await self.period_repo.get_active_period(db, school_id)
        active_session = active_period.session if active_period else None
        active_term = active_period.term if active_period else None

        batch = await self.repo.get_current_batch(
            db=db,
            school_id=school_id,
            class_id=class_id,
            session_id=active_session.id,
            term_id=active_term.id,
        )

        if batch is None:
            return None

        return await self._map_current_class_result(db, batch)

    async def get_class_batches(
        self,
        db,
        class_id,
        school_id,
    ):
        return await self.repo.get_class_batches(
            db=db,
            school_id=school_id,
            class_id=class_id,
        )

    async def get_batch(
        self,
        db,
        batch_id,
    ):
        batch = await self.repo.get_batch_details(
            db,
            batch_id,
        )

        if batch is None:
            raise HTTPException(
                status_code=404,
                detail="Batch not found.",
            )

        return await self._map_current_class_result(db, batch)

    async def approve_result(
        self,
        db,
        batch_id,
        admin,
    ):
        batch = await self.repo.get_batch(
            db,
            batch_id,
            admin.school_id,
        )

        if not batch:
            raise HTTPException(
                status_code=404,
                detail="Result batch not found.",
            )

        committed = False

        try:
            batch.status = "APPROVED"

            await self.repo.save_batch(
                db,
                batch,
            )

            await self.repo.create_approval_log(
                db,
                ResultApproval(
                    school_id=admin.school_id,
                    batch_id=batch.id,
                    action_by=admin.id,
                    action="APPROVED",
                    action_at=datetime.now(UTC),
                ),
            )

            await self.repo.commit(
                db,
            )

            committed = True

            return ResultBatchStatusResponse(
                batch_id=batch.id,
                status=batch.status,
                message="Result approved successfully.",
            )

        finally:
            if not committed:
                await self.repo.rollback(
                    db,
                )

    async def reject_result(
        self,
        db,
        batch_id,
        note,
        admin,
    ):
        batch = await self.repo.get_batch(
            db,
            batch_id,
            admin.school_id,
        )

        if not batch:
            raise HTTPException(
                status_code=404,
                detail="Result batch not found.",
            )

        committed = False

        try:
            batch.status = "REJECTED"
            batch.requires_review = True

            await self.repo.save_batch(
                db,
                batch,
            )

            await self.repo.create_approval_log(
                db,
                ResultApproval(
                    school_id=admin.school_id,
                    batch_id=batch.id,
                    action_by=admin.id,
                    action="REJECTED",
                    note=note,
                    action_at=datetime.now(UTC),
                ),
            )

            await self.repo.commit(
                db,
            )

            committed = True

            return ResultBatchStatusResponse(
                batch_id=batch.id,
                status=batch.status,
                message="Result rejected successfully.",
            )

        finally:
            if not committed:
                await self.repo.rollback(
                    db,
                )

    async def publish_result(
        self,
        db,
        batch_id,
        admin,
    ):
        batch = await self.repo.get_batch(
            db,
            batch_id,
            admin.school_id,
        )

        if not batch:
            raise HTTPException(
                status_code=404,
                detail="Result batch not found.",
            )

        if batch.status != "APPROVED":
            raise HTTPException(
                status_code=400,
                detail="Only approved results can be published.",
            )

        committed = False

        try:
            batch.status = "PUBLISHED"
            batch.published_at = datetime.now(UTC)

            await self.repo.save_batch(
                db,
                batch,
            )

            await self.repo.create_approval_log(
                db,
                ResultApproval(
                    school_id=admin.school_id,
                    batch_id=batch.id,
                    action_by=admin.id,
                    action="PUBLISHED",
                    action_at=datetime.now(UTC),
                ),
            )

            await self.repo.commit(
                db,
            )

            committed = True

            return ResultBatchStatusResponse(
                batch_id=batch.id,
                status=batch.status,
                message="Result published successfully.",
            )

        finally:
            if not committed:
                await self.repo.rollback(
                    db,
                )

    async def unpublish_result(
        self,
        db,
        batch_id,
        admin,
    ):
        """Unpublish a result batch so the assigned teacher can correct it."""
        batch = await self.repo.get_batch(
            db,
            batch_id,
            admin.school_id,
        )

        if not batch:
            raise HTTPException(
                status_code=404,
                detail="Result batch not found.",
            )

        if batch.status != "PUBLISHED":
            raise HTTPException(
                status_code=400,
                detail="Only published results can be unpublished.",
            )

        committed = False

        try:
            batch.status = "REJECTED"
            batch.requires_review = True
            batch.published_at = None

            await self.repo.save_batch(
                db,
                batch,
            )

            await self.repo.create_approval_log(
                db,
                ResultApproval(
                    school_id=admin.school_id,
                    batch_id=batch.id,
                    action_by=admin.id,
                    action="UNPUBLISHED",
                    note="Results unpublished by school administrator for teacher corrections.",
                    action_at=datetime.now(UTC),
                ),
            )

            await self.repo.commit(
                db,
            )

            committed = True

            return ResultBatchStatusResponse(
                batch_id=batch.id,
                status=batch.status,
                message="Result unpublished successfully. The assigned teacher can now make corrections.",
            )

        finally:
            if not committed:
                await self.repo.rollback(
                    db,
                )

    async def update_result_record(
        self,
        db,
        record_id,
        payload,
        user: User,
    ):
        committed = False

        try:
            record = await self.repo.get_record(
                db,
                record_id,
            )

            if not record:
                raise HTTPException(
                    status_code=404,
                    detail="Result record not found.",
                )

            batch = await self.repo.get_batch(
                db=db,
                batch_id=record.batch_id,
                school_id=record.school_id,
            )

            if not batch:
                raise HTTPException(
                    status_code=404,
                    detail="Result batch not found.",
                )

            current_roster_ids = await self._get_current_roster_student_ids(
                db, batch.class_id, batch.session_id, batch.term_id
            )
            if record.student_id not in current_roster_ids:
                raise HTTPException(
                    status_code=409,
                    detail="This student is no longer active in the class. Their result record cannot be edited.",
                )

            # Teachers can only edit editable batches
            if user.role == "TEACHER":
                can_manage = await self.assignment_repo.teacher_can_manage_class(
                    db,
                    user.id,
                    batch.class_id,
                )

                if not can_manage:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="You are not assigned to this class.",
                    )

                if batch.status not in (
                    "DRAFT",
                    "SUBMITTED",
                    "REJECTED",
                ):
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Results can no longer be edited.",
                    )

            effective_ratio = self._normalise_score_ratio(
                getattr(batch, "score_ratio", None)
            )
            ca_max, exam_max = self._score_limits(effective_ratio)
            if float(payload.ca_score or 0) > ca_max:
                raise HTTPException(
                    status_code=422,
                    detail=f"CA score cannot exceed {ca_max:g} for this result batch.",
                )
            if float(payload.exam_score or 0) > exam_max:
                raise HTTPException(
                    status_code=422,
                    detail=f"Examination score cannot exceed {exam_max:g} for this result batch.",
                )

            total = round(float(payload.ca_score) + float(payload.exam_score), 2)

            grade, remark = self.calculate_grade(
                total,
            )

            record.ca_score = payload.ca_score
            record.exam_score = payload.exam_score
            record.total_score = total
            record.grade = grade
            record.remark = remark
            record.teacher_comment = payload.teacher_comment
            record.is_entered = True
            record.ca_entered = True
            record.exam_entered = True

            await self.repo.update_record(
                db,
                record,
            )

            await self._recalculate_batch(
                db=db,
                batch_id=record.batch_id,
                school_id=record.school_id,
            )

            await self.repo.commit(db)
            committed = True

            return {
                "message": "Result updated successfully.",
            }

        finally:
            if not committed:
                await self.repo.rollback(db)

    async def update_teacher_comment(
        self,
        db,
        record_id,
        comment,
    ):
        record = await self.repo.get_record(
            db,
            record_id,
        )

        if not record:
            raise HTTPException(
                status_code=404,
                detail="Result record not found.",
            )

        committed = False

        try:
            record.teacher_comment = comment

            await self.repo.update_record(
                db,
                record,
            )

            await self.repo.commit(
                db,
            )

            committed = True

            return {
                "message": "Teacher comment updated successfully.",
            }

        finally:
            if not committed:
                await self.repo.rollback(
                    db,
                )

    async def get_class_results(
        self,
        db,
        school_id,
        class_id,
        session_id=None,
        term_id=None,
    ):
        if session_id is None or term_id is None:
            active_period = await self.period_repo.get_active_period(db, school_id)
            if session_id is None:
                session_id = active_period.session_id if active_period else None
            if term_id is None:
                term_id = active_period.term_id if active_period else None

        if session_id is None or term_id is None:
            raise HTTPException(
                status_code=400,
                detail="An active academic session and term are required.",
            )

        batch = await self.repo.get_class_result_batch(
            db=db,
            school_id=school_id,
            class_id=class_id,
            session_id=session_id,
            term_id=term_id,
        )

        # No batch yet -> return empty response
        if batch is None:
            return ClassResultResponse(
                batch_id=None,
                class_id=class_id,
                session_id=session_id,
                term_id=term_id,
                status="NOT_UPLOADED",
                editable=True,
                score_ratio=(await self.get_score_settings(db, school_id))["result_score_ratio"],
                subjects=[],
                students=[],
            )

        return await self._map_current_class_result(db, batch)

    async def update_principal_comment(
        self, db, batch_id, student_id, school_id, comment: str | None
    ):
        batch = await self.repo.get_batch_with_records(
            db=db, batch_id=batch_id, school_id=school_id
        )
        if not batch:
            raise HTTPException(status_code=404, detail="Result batch not found.")
        summary = await self.repo.get_student_summary(db, batch_id, student_id)
        if not summary:
            raise HTTPException(status_code=404, detail="Student result summary not found.")
        if batch.status not in ("APPROVED", "PUBLISHED"):
            raise HTTPException(
                status_code=400,
                detail="Principal remarks can only be added after results are approved.",
            )
        summary.principal_comment = (comment or "").strip() or None
        await self.repo.commit(db)
        return {"message": "Principal's remark saved successfully."}

    async def get_student_result(
        self,
        db,
        student,
        session_id,
        term_id,
    ):
        result = await self.repo.get_student_published_result(
            db,
            student.school_id,
            student.id,
            session_id,
            term_id,
        )

        if not result:
            return StudentResultApiResponse(
                published=False,
                message="Your result has not been published yet.",
                data=None,
            )

        mapped_result = ResultMapper.student_result(result)
        show_positions = getattr(result["batch"].school, "show_result_positions", True)
        mapped_result.show_result_positions = show_positions
        if not show_positions:
            mapped_result.position = None

        return StudentResultApiResponse(
            published=True,
            message="Result available.",
            data=mapped_result,
        )

    async def get_student_result_for_pdf(
        self,
        db,
        student,
        session_id,
        term_id,
    ):
        user = (
            await db.execute(
                select(User)
                .options(selectinload(User.student_profile))
                .where(User.id == student.id)
            )
        ).scalar_one()

        result = await self.repo.get_student_published_result(
            db=db,
            school_id=student.school_id,
            student_id=student.id,
            session_id=session_id,
            term_id=term_id,
        )

        if not result:
            raise HTTPException(
                status_code=404,
                detail="Result has not been published.",
            )

        response = ResultMapper.student_result(result)

        batch = result["batch"]
        school = batch.school

        meta = await self.repo.get_batch_report_meta(
            db=db,
            batch_id=batch.id,
        )
        class_teacher = meta.get("class_teacher")

        principal = meta.get("principal")

        class_teacher_name = None

        if class_teacher:
            class_teacher_name = (
                f"{getattr(class_teacher, 'first_name', '')} "
                f"{getattr(class_teacher, 'last_name', '')}"
            ).strip()

            if not class_teacher_name:
                class_teacher_name = getattr(
                    class_teacher,
                    "username",
                    None,
                )

        principal_name = (getattr(school, "contact_person", None) or "").strip() or None

        if not principal_name and principal:
            principal_name = (
                f"{getattr(principal, 'first_name', '')} {getattr(principal, 'last_name', '')}"
            ).strip()

            if not principal_name:
                principal_name = getattr(
                    principal,
                    "username",
                    None,
                )

        return {
            "score_ratio": self._normalise_score_ratio(
                getattr(batch, "score_ratio", None)
            ),
            "school": {
                "id": school.id if school else None,
                "name": school.name if school else "",
                "logo": getattr(school, "logo_url", None),
                "logo_url": getattr(school, "logo_url", None),
                "official_stamp_url": getattr(school, "official_stamp_url", None),
                "show_result_positions": getattr(school, "show_result_positions", True),
                "address": getattr(school, "address", ""),
                "phone": getattr(school, "phone", ""),
                "email": getattr(school, "email", ""),
                "website": getattr(school, "website", ""),
            },
            "student": {
                "id": student.id,
                "name": f"{student.first_name} {student.last_name}",
                "first_name": student.first_name,
                "last_name": student.last_name,
                "admission_number": getattr(
                    user.student_profile,
                    "admission_number",
                    None,
                ),
                "passport": getattr(user, "avatar_url", None),
                "class_name": batch.school_class.name if batch.school_class else "",
                "class_id": batch.class_id,
            },
            "session": batch.session.name if batch.session else "",
            "term": batch.term.name if batch.term else "",
            "summary": {
                "total_score": response.total_score,
                "average_score": response.average_score,
                "position": response.position,
                "passed_subjects": response.passed_subjects,
                "failed_subjects": response.failed_subjects,
                "subjects_offered": len(response.subjects),
                "principal_comment": response.principal_comment,
            },
            "result_date": batch.published_at or batch.created_at,
            "class_statistics": ResultMapper.class_statistics(
                meta["batch"],
                visible_student_ids=await self._get_current_roster_student_ids(
                    db, batch.class_id, batch.session_id, batch.term_id
                ),
            ),
            "staff": {
                "class_teacher": class_teacher_name,
                "principal": principal_name,
            },
            "subjects": self._unique_pdf_subjects(response.subjects),
        }

    @staticmethod
    def _unique_pdf_subjects(subjects):
        """Return one printable row for each normalized subject name."""
        seen_names = set()
        output = []
        for subject in subjects:
            subject_name = str(subject.subject_name or "").strip()
            normalized_name = " ".join(subject_name.casefold().split())
            if normalized_name and normalized_name in seen_names:
                continue
            if normalized_name:
                seen_names.add(normalized_name)

            output.append(
                {
                    "subject_name": subject.subject_name,
                    "ca_score": subject.ca_score,
                    "exam_score": subject.exam_score,
                    "total_score": subject.total_score,
                    "grade": subject.grade,
                    "remark": subject.remark,
                    "teacher_comment": subject.teacher_comment,
                }
            )
        return output

    async def get_approval_history(
        self,
        db,
        batch_id,
        school_id,
    ):
        batch = await self.repo.get_batch(
            db,
            batch_id,
            school_id,
        )

        if not batch:
            raise HTTPException(
                status_code=404,
                detail="Result batch not found.",
            )

        history = await self.repo.get_approval_history(
            db,
            batch_id,
        )

        return ResultMapper.approval_history(
            history,
        )

    async def update_results(
        self,
        db,
        batch_id,
        payload,
        teacher,
    ):
        batch = await self.repo.get_batch(
            db=db,
            batch_id=batch_id,
            school_id=teacher.school_id,
        )

        if batch is None:
            raise HTTPException(
                status_code=404,
                detail="Result batch not found.",
            )

        if payload.class_id != batch.class_id:
            raise HTTPException(
                status_code=400,
                detail="The selected class does not match this result batch.",
            )

        can_manage = await self.assignment_repo.teacher_has_class_access(
            db,
            teacher.id,
            batch.class_id,
        )

        if not can_manage:
            raise HTTPException(
                status_code=403,
                detail="You are not assigned to this class.",
            )

        if batch.status not in (
            "DRAFT",
            "REJECTED",
        ):
            raise HTTPException(
                status_code=400,
                detail="This batch can no longer be edited.",
            )

        committed = False

        try:
            # Keep rejected batches in REJECTED state after saving edits so
            # the explicit resubmit endpoint can validate and record the
            # resubmission. Ordinary drafts remain drafts.
            update_status = "REJECTED" if batch.status == "REJECTED" else "DRAFT"
            updated_batch, _ = await self._save_batch(
                db=db,
                payload=payload,
                teacher=teacher,
                status=update_status,
                existing_batch=batch,
            )

            await self.repo.commit(db)

            committed = True

            return ResultSubmissionResponse(
                batch_id=updated_batch.id,
                created=False,
                status=updated_batch.status,
                message="Result draft updated successfully.",
            )

        finally:
            if not committed:
                await self.repo.rollback(db)

    async def view_batch(
        self,
        db,
        batch_id,
        teacher,
    ):
        batch = await self.repo.get_batch_details(
            db=db,
            batch_id=batch_id,
        )

        if batch is None:
            raise HTTPException(
                status_code=404,
                detail="Result batch not found.",
            )

        can_manage = await self.assignment_repo.teacher_has_class_access(
            db,
            teacher.id,
            batch.class_id,
        )

        if not can_manage:
            raise HTTPException(
                status_code=403,
                detail="You are not assigned to this class.",
            )

        return await self._map_current_class_result(db, batch)


result_service = ResultService()
