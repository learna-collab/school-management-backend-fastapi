from fastapi import HTTPException

from app.repositories.dashboard_repository import DashboardRepository
from app.repositories.teacher_assignment_repository import teacher_assignment_repository


class TeacherService:
    def __init__(self):
        self.repo = teacher_assignment_repository
        self.session_repo = DashboardRepository()

    async def get_classes(
        self,
        db,
        teacher,
    ):
        assignments = await self.repo.get_teacher_classes(
            db,
            teacher.id,
        )

        unique_classes = {}

        for item in assignments:
            class_id = str(item.class_id)

            if class_id not in unique_classes:
                unique_classes[class_id] = {
                    "id": class_id,
                    "name": item.school_class.name,
                }

        return list(unique_classes.values())

    async def get_class_students(self, db, user, class_id, school_id):
        has_access = await self.repo.teacher_has_class_access(
            db=db,
            teacher_id=user.id,
            class_id=class_id,
        )

        if not has_access:
            raise ValueError("You are not assigned to this class")

        active_session = await self.session_repo.get_active_session(
            db,
            user.school_id,
        )

        active_term = await self.session_repo.get_active_term(
            db,
            user.school_id,
        )

        students = await self.repo.get_students_by_class(
            db=db,
            class_id=class_id,
            session_id=active_session.id,
            term_id=active_term.id,
        )

        return [
            {
                "id": str(student.user.id),
                "first_name": student.user.first_name,
                "last_name": student.user.last_name,
                "email": student.user.email,
                "admission_number": student.admission_number,
            }
            for student in students
        ]

    async def get_subjects(
        self,
        db,
        teacher,
        class_id,
    ):
        access = await self.repo.teacher_has_class_access(
            db,
            teacher.id,
            class_id,
        )

        if not access:
            raise HTTPException(
                status_code=403,
                detail="You are not assigned to this class",
            )

        # Academic Setup's ClassSubject mappings are the source of truth for
        # the subjects a class should assess. Do not union these with
        # TeacherClassSubject: that older assignment table can retain extra
        # subjects from a previous curriculum and inflate the teacher's
        # result grid (for example, 11 rows where the current setup has 9).
        # Keep the old teacher-specific source only as a compatibility
        # fallback for classes that have never been configured with
        # class-wide subject mappings.
        class_assignments = await self.repo.get_class_subjects(
            db,
            class_id,
        )

        if class_assignments:
            subject_assignments = class_assignments
        else:
            subject_assignments = await self.repo.get_teacher_subjects(
                db,
                teacher.id,
                class_id,
            )

        unique_subjects = {}

        def subject_display_name(subject):
            stored_name = (subject.name or "").strip()
            if stored_name:
                return stored_name

            template_subject = getattr(subject, "template_subject", None)
            template_name = (getattr(template_subject, "name", None) or "").strip()
            if template_name:
                return template_name

            code = (subject.code or "").strip()
            return f"Subject ({code})" if code else "Unnamed subject"

        def add_subject(subject):
            if not subject or subject.school_id != teacher.school_id:
                return

            subject_id = str(subject.id)
            display_name = subject_display_name(subject)
            normalized_name = " ".join(display_name.casefold().split())
            key = (
                normalized_name
                if normalized_name and normalized_name != "unnamed subject"
                else f"subject-id:{subject_id}"
            )
            unique_subjects.setdefault(
                key,
                {"id": subject_id, "name": display_name},
            )

        for item in subject_assignments:
            add_subject(item.subject)

        return sorted(
            unique_subjects.values(),
            key=lambda subject: (subject["name"].casefold(), subject["id"]),
        )


teacher_service = TeacherService()
