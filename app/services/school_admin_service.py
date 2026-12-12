from io import BytesIO
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import delete, select, update
from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from app.models.enrollment import StudentEnrollment
from app.models.result_batch import ResultBatch
from app.models.result_record import ResultRecord
from app.models.result_summary import ResultSummary
from app.repositories.attendance_repository import attendance_repository
from app.repositories.result_repository import result_repository
from app.repositories.school_admin_repository import school_admin_repo
from app.repositories.teacher_assignment_repository import teacher_assignment_repository
from app.schemas.school_admin import (
    UpdateClassRequest,
    UpdateStudentRequest,
    UpdateSubjectRequest,
    UpdateTeacherRequest,
)
from app.services.school_assignment_service import school_assignment_service
from app.services.subject_deletion_service import subject_deletion_service


class SchoolAdminService:
    def __init__(self):
        self.repo = school_admin_repo
        self.attendance_repo = attendance_repository
        self.result_repo = result_repository
        self.assignment_service = school_assignment_service

    async def _remove_student_from_live_academic_records(
        self, db, school_id: UUID, student_id: UUID
    ) -> None:
        """Detach an inactive student from live class rosters and open results.

        Enrollment history and approved/published result records are retained.
        Rows in draft/rejected/submitted batches are removed so stale students
        cannot reappear in a teacher's active result-entry records.
        """
        await db.execute(
            update(StudentEnrollment)
            .where(
                StudentEnrollment.school_id == school_id,
                StudentEnrollment.student_id == student_id,
                StudentEnrollment.is_current.is_(True),
            )
            .values(is_current=False)
        )

        pending_batch_ids = select(ResultBatch.id).where(
            ResultBatch.school_id == school_id,
            ResultBatch.status.in_(("DRAFT", "REJECTED", "SUBMITTED")),
        )
        await db.execute(
            delete(ResultRecord).where(
                ResultRecord.school_id == school_id,
                ResultRecord.student_id == student_id,
                ResultRecord.batch_id.in_(pending_batch_ids),
            )
        )
        await db.execute(
            delete(ResultSummary).where(
                ResultSummary.school_id == school_id,
                ResultSummary.student_id == student_id,
                ResultSummary.batch_id.in_(pending_batch_ids),
            )
        )

    # =========================
    # STATS
    # =========================
    async def get_stats(self, db, school_id: str):
        students = await self.repo.count_students(db, school_id)
        teachers = await self.repo.count_teachers(db, school_id)
        classes = await self.repo.count_classes(db, school_id)

        return {
            "students": students,
            "teachers": teachers,
            "classes": classes,
        }

    # =========================
    # STUDENTS
    # =========================
    async def get_students(self, db, school_id: str):
        users = await self.repo.get_students(db, school_id)

        return [
            {
                "id": str(t.id),
                "first_name": t.first_name,
                "last_name": t.last_name,
                "email": t.email,
                "is_active": t.is_active,
                "profile_completed": t.profile_completed,
                "created_at": t.created_at,
            }
            for t in users
        ]

    # =========================
    # TEACHERS
    # =========================
    async def get_teachers(self, db, school_id: str):
        users = await self.repo.get_teachers(db, school_id)

        return [
            {
                "id": str(t.id),
                "first_name": t.first_name,
                "last_name": t.last_name,
                "email": t.email,
                "is_active": t.is_active,
                "profile_completed": t.profile_completed,
                "created_at": t.created_at,
            }
            for t in users
        ]

    async def delete_student(self, db, school_id: str, student_id: str):
        student = await self.repo.get_student_by_id(
            db,
            UUID(str(school_id)),
            UUID(str(student_id)),
        )
        if not student:
            raise HTTPException(status_code=404, detail="Student not found.")
        already_inactive = not student.is_active
        # Deactivate rather than hard-delete. Always run the cleanup, even for
        # an already-inactive student, so this endpoint also repairs older
        # deletions that left current enrollment/draft-result rows behind.
        student.is_active = False
        await self._remove_student_from_live_academic_records(
            db, UUID(str(school_id)), student.id
        )
        await self.repo.commit(db)
        return {
            "message": (
                "Student was already inactive; stale class and pending-result records were cleaned."
                if already_inactive
                else "Student deleted from active classes and pending results. Approved/published history was preserved."
            )
        }

    async def permanently_remove_student(self, db, school_id: str, student_id: str):
        """Detach a student from this school without destroying academic history.

        User/result/attendance/enrolment rows are intentionally retained because
        historical records reference the student. The account is deactivated and
        both tenant links are cleared so it no longer belongs to this school.
        """
        student = await self.repo.get_student_by_id(
            db, UUID(str(school_id)), UUID(str(student_id))
        )
        if not student:
            raise HTTPException(status_code=404, detail="Student not found in this school.")

        student.is_active = False
        await self._remove_student_from_live_academic_records(
            db, UUID(str(school_id)), student.id
        )
        student.school_id = None
        if student.student_profile is not None:
            student.student_profile.school_id = None

        await self.repo.commit(db)
        return {
            "message": "Student permanently removed from this school. Historical academic and financial records have been retained.",
            "student_id": str(student_id),
        }

    async def delete_teacher(self, db, school_id: str, teacher_id: str):
        teacher = await self.repo.get_teacher_by_id(
            db,
            UUID(str(school_id)),
            UUID(str(teacher_id)),
        )
        if not teacher:
            raise HTTPException(status_code=404, detail="Teacher not found.")
        if not teacher.is_active:
            return {"message": "Teacher account is already inactive."}

        # Keep lesson/attendance/assignment history while preventing login.
        teacher.is_active = False
        await self.repo.commit(db)
        return {"message": "Teacher deleted from the active directory. Historical records were preserved."}

    async def update_student(
        self,
        db,
        school_id: str,
        student_id: str,
        payload: UpdateStudentRequest,
    ):
        school_uuid = UUID(str(school_id))
        student_uuid = UUID(str(student_id))

        student = await self.repo.get_student_by_id(
            db,
            school_uuid,
            student_uuid,
        )

        if not student:
            raise HTTPException(
                status_code=404,
                detail="Student not found",
            )

        profile = student.student_profile

        if not profile:
            raise HTTPException(
                status_code=404,
                detail="Student profile not found",
            )

        # --------------------------------------------------
        # RESOLVE CLASS
        # --------------------------------------------------

        school_class = await self.repo.get_class_by_name(
            db=db,
            school_id=school_uuid,
            class_name=payload.class_name,
        )

        if not school_class:
            raise HTTPException(
                status_code=404,
                detail=f"Class '{payload.class_name}' not found.",
            )

        # --------------------------------------------------
        # UPDATE USER INFORMATION
        # --------------------------------------------------

        student.first_name = payload.first_name.strip()
        student.last_name = payload.last_name.strip()
        student.email = str(payload.email).strip().lower()

        # --------------------------------------------------
        # UPDATE STUDENT PROFILE
        # --------------------------------------------------

        profile.gender = payload.gender.strip()
        profile.date_of_birth = payload.date_of_birth
        profile.admission_date = payload.admission_date

        db.add(student)
        db.add(profile)

        # --------------------------------------------------
        # UPDATE ACTIVE SESSION CLASS ENROLLMENT
        # --------------------------------------------------

        assignment = await self.assignment_service.update_student_class(
            db=db,
            student_id=student_uuid,
            class_id=school_class.id,
            school_id=school_uuid,
        )

        if not assignment["success"]:
            raise HTTPException(
                status_code=409,
                detail=assignment["message"],
            )

        # --------------------------------------------------
        # COMMIT ALL CHANGES
        # --------------------------------------------------

        try:
            await self.repo.commit(db)
            await self.repo.refresh(db, student)
            await self.repo.refresh(db, profile)

        except Exception:
            await db.rollback()
            raise

        return {
            "message": "Student updated successfully.",
            "student": {
                "id": str(student.id),
                "first_name": student.first_name,
                "last_name": student.last_name,
                "email": student.email,
                "gender": profile.gender,
                "date_of_birth": profile.date_of_birth,
                "admission_date": profile.admission_date,
                "class_name": school_class.name,
            },
        }

    async def update_teacher(
        self,
        db,
        school_id: str,
        teacher_id: str,
        payload: UpdateTeacherRequest,
    ):
        teacher = await self.repo.get_teacher_by_id(
            db,
            school_id,
            teacher_id,
        )

        if not teacher:
            raise HTTPException(
                status_code=404,
                detail="Teacher not found",
            )

        teacher.first_name = payload.first_name
        teacher.last_name = payload.last_name
        teacher.email = payload.email

        await self.repo.commit(db)

        return {
            "message": "Teacher updated successfully",
        }

    async def update_class(
        self,
        db,
        school_id: str,
        class_id: str,
        payload: UpdateClassRequest,
    ):
        school_class = await self.repo.get_class_by_id(
            db,
            school_id,
            class_id,
        )

        if not school_class:
            raise HTTPException(
                status_code=404,
                detail="Class not found",
            )

        school_class.name = payload.name
        school_class.level = payload.level

        await self.repo.commit(db)

        return {
            "message": "Class updated successfully",
        }

    async def update_subject(
        self,
        db,
        school_id: str,
        subject_id: str,
        payload: UpdateSubjectRequest,
    ):
        subject = await self.repo.get_subject_by_id(
            db,
            school_id,
            subject_id,
        )

        if not subject:
            raise HTTPException(
                status_code=404,
                detail="Subject not found",
            )

        subject.name = payload.name

        await self.repo.commit(db)

        return {
            "message": "Subject updated successfully",
        }

    async def delete_subject(
        self,
        db,
        school_id: str,
        subject_id: str,
    ):
        return await subject_deletion_service.delete_subject(
            db=db,
            school_id=UUID(str(school_id)),
            subject_id=UUID(str(subject_id)),
        )

    async def export_results(
        self,
        db,
        school_id,
        session_id,
        term_id,
        class_id,
    ):
        batch = await self.result_repo.get_class_result_batch(
            db=db,
            school_id=school_id,
            class_id=class_id,
            session_id=session_id,
            term_id=term_id,
        )

        if not batch:
            raise HTTPException(
                status_code=404, detail="No results found for this class"
            )

        wb = Workbook()
        ws = wb.active
        ws.title = "Class Results"

        # Professional title
        ws.merge_cells("A1:F1")
        ws["A1"] = "CLASS RESULT SHEET"
        ws["A1"].font = Font(size=16, bold=True)
        ws["A1"].alignment = Alignment(horizontal="center")

        # Summary headers
        headers = [
            "Student Name",
            "Position",
            "Average",
            "Total",
            "Passed",
            "Failed",
        ]

        header_row = 3
        ws.append([])
        ws.append(headers)

        header_fill = PatternFill(
            start_color="1F4E78",
            end_color="1F4E78",
            fill_type="solid",
        )

        header_font = Font(color="FFFFFF", bold=True)
        center = Alignment(horizontal="center", vertical="center")

        thin = Side(style="thin", color="D9D9D9")
        border = Border(left=thin, right=thin, top=thin, bottom=thin)

        for cell in ws[header_row]:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = center
            cell.border = border

        current_row = header_row + 1

        # Only export students who are still active in this class/session.
        active_profiles = await teacher_assignment_repository.get_students_by_class(
            db=db,
            class_id=batch.class_id,
            session_id=batch.session_id,
            term_id=batch.term_id,
        )
        active_student_ids = {profile.user_id for profile in active_profiles}

        summaries = sorted(
            (s for s in batch.summaries if s.student_id in active_student_ids),
            key=lambda s: (s.position if s.position is not None else 9999),
        )

        for summary in summaries:
            student_name = (
                f"{summary.student.first_name} {summary.student.last_name}"
                if summary.student
                else ""
            )

            # Summary row
            ws.cell(current_row, 1, student_name)
            ws.cell(current_row, 2, summary.position)
            ws.cell(current_row, 3, summary.average_score)
            ws.cell(current_row, 4, summary.total_score)
            ws.cell(current_row, 5, summary.passed_subjects)
            ws.cell(current_row, 6, summary.failed_subjects)

            for col in range(1, 7):
                cell = ws.cell(current_row, col)
                cell.border = border
                if col > 1:
                    cell.alignment = center

            # Emphasize student summary row
            for col in range(1, 7):
                ws.cell(current_row, col).font = Font(bold=True)

            summary_row = current_row
            current_row += 1

            # Subject detail header
            detail_header_row = current_row
            detail_headers = ["Subject", "CA", "Exam", "Total", "Grade", "Remark"]

            for idx, value in enumerate(detail_headers, start=1):
                cell = ws.cell(detail_header_row, idx + 1, value)  # start from column B
                cell.fill = PatternFill(
                    start_color="D9EAF7",
                    end_color="D9EAF7",
                    fill_type="solid",
                )
                cell.font = Font(bold=True, size=10)
                cell.alignment = center
                cell.border = border

            current_row += 1

            # Subject rows for this student
            student_records = [
                r for r in batch.records
                if r.student_id == summary.student_id
                and r.student_id in active_student_ids
            ]

            start_group_row = current_row

            for record in student_records:
                ws.cell(current_row, 2, getattr(record.subject, "name", ""))
                ws.cell(current_row, 3, record.ca_score)
                ws.cell(current_row, 4, record.exam_score)
                ws.cell(current_row, 5, record.total_score)
                ws.cell(current_row, 6, record.grade)
                ws.cell(current_row, 7, record.remark)

                for col in range(2, 8):
                    cell = ws.cell(current_row, col)
                    cell.border = border
                    if col in [3, 4, 5, 6]:
                        cell.alignment = center

                current_row += 1

            end_group_row = current_row - 1

            # Group subject rows so Excel can expand/collapse them
            if end_group_row >= start_group_row:
                ws.row_dimensions.group(
                    start_group_row,
                    end_group_row,
                    hidden=False,
                    outline_level=1,
                )

            # Add spacing row
            current_row += 1

        # Freeze pane below headers
        ws.freeze_panes = "A4"

        # Auto-size columns
        for col_idx in range(1, 8):
            column_letter = get_column_letter(col_idx)
            max_length = 0

            for cell in ws[column_letter]:
                value = str(cell.value) if cell.value is not None else ""
                max_length = max(max_length, len(value))

            ws.column_dimensions[column_letter].width = min(max_length + 4, 35)

        output = BytesIO()
        wb.save(output)
        output.seek(0)

        filename = "class_results.xlsx"

        return StreamingResponse(
            output,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    async def export_attendance(
        self,
        db,
        school_id: str,
        session_id: str,
        term_id: str,
    ):
        rows = await self.attendance_repo.get_attendance_analytics(
            db=db,
            school_id=school_id,
            session_id=session_id,
            term_id=term_id,
        )

        return rows


school_admin_service = SchoolAdminService()
