from collections import defaultdict

from app.schemas.result_responses import (
    ApprovalHistoryItem,
    ClassResultResponse,
    ClassStudentResponse,
    ClassSubjectResponse,
    StudentResultResponse,
    SubjectResultResponse,
)


class ResultMapper:
    @staticmethod
    def _unique_subject_records(records):
        """Choose one result record per visible subject name.

        A fully entered record wins over an untouched legacy duplicate. When
        completion is equal, the most recently updated record wins. This keeps
        the latest entered mark visible without deleting historical records.
        """
        preferred = {}

        for record in records:
            subject_name = str(record.subject.name or "").strip()
            normalized_name = " ".join(subject_name.casefold().split())
            key = normalized_name or str(record.subject_id)

            completed_components = int(bool(record.ca_entered)) + int(
                bool(record.exam_entered)
            )
            updated_at = getattr(record, "updated_at", None) or getattr(
                record, "created_at", None
            )
            try:
                updated_timestamp = updated_at.timestamp() if updated_at else 0.0
            except (AttributeError, OSError, ValueError):
                updated_timestamp = 0.0

            priority = (
                int(bool(record.ca_entered and record.exam_entered)),
                completed_components,
                updated_timestamp,
            )

            current = preferred.get(key)
            if current is None or priority > current[0]:
                preferred[key] = (priority, record)

        return sorted(
            (entry[1] for entry in preferred.values()),
            key=lambda record: (
                str(record.subject.name or "").strip().casefold(),
                str(record.subject_id),
            ),
        )

    @staticmethod
    def _grade_for_total(total_score: float) -> str:
        if total_score >= 70:
            return "A"
        if total_score >= 60:
            return "B"
        if total_score >= 50:
            return "C"
        if total_score >= 45:
            return "D"
        if total_score >= 40:
            return "E"
        return "F"

    @staticmethod
    def _student_metrics(records):
        completed_records = [
            record
            for record in ResultMapper._unique_subject_records(records)
            if record.ca_entered and record.exam_entered
        ]
        total_score = round(
            sum(
                round(float(record.ca_score or 0) + float(record.exam_score or 0), 2)
                for record in completed_records
            ),
            2,
        )
        subject_count = len(completed_records)
        average_score = (
            round(total_score / subject_count, 2) if subject_count else 0.0
        )
        failed_subjects = sum(
            ResultMapper._grade_for_total(
                round(float(record.ca_score or 0) + float(record.exam_score or 0), 2)
            ) == "F"
            for record in completed_records
        )
        return {
            "total_score": total_score,
            "average_score": average_score,
            "subjects_offered": subject_count,
            "passed_subjects": subject_count - failed_subjects,
            "failed_subjects": failed_subjects,
        }

    @staticmethod
    def _batch_student_metrics(records):
        grouped = defaultdict(list)
        for record in records or []:
            grouped[record.student_id].append(record)
        return {
            student_id: ResultMapper._student_metrics(student_records)
            for student_id, student_records in grouped.items()
        }

    @staticmethod
    def _positions_for_metrics(metrics_by_student):
        scored_students = [
            (student_id, metrics["total_score"])
            for student_id, metrics in metrics_by_student.items()
            if metrics["subjects_offered"] > 0
        ]
        scored_students.sort(key=lambda item: item[1], reverse=True)

        positions = {}
        current_position = 0
        previous_score = None
        for index, (student_id, total_score) in enumerate(scored_students, start=1):
            if total_score != previous_score:
                current_position = index
            positions[student_id] = current_position
            previous_score = total_score
        return positions

    @staticmethod
    def class_statistics(batch, visible_student_ids=None):
        """Calculate class statistics for the supplied active roster.

        When ``visible_student_ids`` is omitted, preserve the legacy all-batch
        behaviour for callers that explicitly request historical statistics.
        """
        records = list(batch.records or [])
        summaries = list(batch.summaries or [])
        if visible_student_ids is not None:
            records = [r for r in records if r.student_id in visible_student_ids]
            summaries = [s for s in summaries if s.student_id in visible_student_ids]

        metrics_by_student = ResultMapper._batch_student_metrics(records)
        averages = [
            metrics_by_student.get(
                summary.student_id,
                {"average_score": 0.0},
            )["average_score"]
            for summary in summaries
        ]
        return {
            "class_size": len(summaries),
            "highest_average": max(averages, default=0.0),
            "lowest_average": min(averages, default=0.0),
            "class_average": round(sum(averages) / len(averages), 2) if averages else 0.0,
        }

    @staticmethod
    def approval_history(history):
        return [
            ApprovalHistoryItem(
                id=item.id,
                action=item.action,
                note=item.note,
                action_by=item.action_by,
                action_at=item.action_at,
            )
            for item in history
        ]

    # ======================================================
    # CLASS RESULT SHEET
    # ======================================================

    @staticmethod
    def class_result(batch, visible_student_ids=None):
        """Map a batch to the current class result sheet.

        ``visible_student_ids`` is the active, currently enrolled roster for
        this batch's class and academic session. Historical result rows remain
        stored, but students who have been removed from the class or
        deactivated are not included in the live class result sheet.
        """
        visible_summaries = list(batch.summaries or [])
        visible_records = list(batch.records or [])

        if visible_student_ids is not None:
            visible_summaries = [
                summary
                for summary in visible_summaries
                if summary.student_id in visible_student_ids
            ]
            visible_records = [
                record
                for record in visible_records
                if record.student_id in visible_student_ids
            ]

        grouped = defaultdict(list)
        for record in visible_records:
            grouped[record.student_id].append(record)

        metrics_by_student = ResultMapper._batch_student_metrics(visible_records)
        positions = ResultMapper._positions_for_metrics(metrics_by_student)

        unique_batch_records = ResultMapper._unique_subject_records(visible_records)
        subject_map = {}
        for record in unique_batch_records:
            display_name = " ".join(str(record.subject.name or "").split())
            normalized_name = display_name.casefold()
            subject_map[normalized_name or str(record.subject_id)] = ClassSubjectResponse(
                subject_id=record.subject_id,
                subject_name=display_name,
            )

        subjects = sorted(
            subject_map.values(),
            key=lambda item: (item.subject_name or "").casefold(),
        )

        sorted_summaries = sorted(
            visible_summaries,
            key=lambda summary: (
                positions.get(summary.student_id) is None,
                positions.get(summary.student_id) or 0,
            ),
        )

        students = []
        for summary in sorted_summaries:
            student = summary.student
            student_subjects = []
            for record in ResultMapper._unique_subject_records(
                grouped.get(student.id, [])
            ):
                student_subjects.append(
                    SubjectResultResponse(
                        record_id=record.id,
                        subject_id=record.subject_id,
                        subject_name=" ".join(str(record.subject.name or "").split()),
                        ca_score=record.ca_score,
                        exam_score=record.exam_score,
                        total_score=record.total_score,
                        grade=record.grade,
                        remark=record.remark,
                        teacher_comment=record.teacher_comment,
                        is_entered=record.is_entered,
                        ca_entered=record.ca_entered,
                        exam_entered=record.exam_entered,
                    )
                )

            metrics = metrics_by_student.get(
                student.id,
                {
                    "total_score": 0,
                    "average_score": 0.0,
                    "passed_subjects": 0,
                    "failed_subjects": 0,
                },
            )
            students.append(
                ClassStudentResponse(
                    student_id=student.id,
                    student_name=f"{student.first_name} {student.last_name}",
                    total_score=metrics["total_score"],
                    average_score=metrics["average_score"],
                    position=positions.get(student.id),
                    passed_subjects=metrics["passed_subjects"],
                    failed_subjects=metrics["failed_subjects"],
                    principal_comment=summary.principal_comment,
                    subjects=student_subjects,
                )
            )

        return ClassResultResponse(
            batch_id=batch.id,
            class_id=batch.class_id,
            session_id=batch.session_id,
            term_id=batch.term_id,
            status=batch.status,
            editable=batch.status
            in (
                "DRAFT",
                "SUBMITTED",
                "REJECTED",
            ),
            score_ratio=getattr(batch, "score_ratio", "60:40") or "60:40",
            subjects=subjects,
            students=students,
        )

    # ======================================================
    # SINGLE STUDENT RESULT
    # ======================================================

    @staticmethod
    def student_result(result):
        """Convert a student's published result using unique subject names."""
        summary = result["summary"]
        records = result["records"]
        student = summary.student
        batch = result["batch"]

        unique_records = ResultMapper._unique_subject_records(records)
        subjects = [
            SubjectResultResponse(
                record_id=record.id,
                subject_id=record.subject_id,
                subject_name=" ".join(str(record.subject.name or "").split()),
                ca_score=record.ca_score,
                exam_score=record.exam_score,
                total_score=round(
                    float(record.ca_score or 0) + float(record.exam_score or 0), 2
                ) if record.ca_entered and record.exam_entered else 0.0,
                grade=ResultMapper._grade_for_total(
                    round(float(record.ca_score or 0) + float(record.exam_score or 0), 2)
                ) if record.ca_entered and record.exam_entered else "—",
                remark=record.remark,
                teacher_comment=record.teacher_comment,
                is_entered=record.ca_entered and record.exam_entered,
                ca_entered=record.ca_entered,
                exam_entered=record.exam_entered,
            )
            for record in unique_records
        ]

        metrics_by_student = ResultMapper._batch_student_metrics(
            getattr(batch, "records", None) or records
        )
        metrics = metrics_by_student.get(
            student.id,
            ResultMapper._student_metrics(unique_records),
        )
        positions = ResultMapper._positions_for_metrics(metrics_by_student)

        return StudentResultResponse(
            student_id=student.id,
            student_name=f"{student.first_name} {student.last_name}",
            class_name=batch.school_class.name,
            session_name=batch.session.name,
            term_name=batch.term.name,
            total_score=metrics["total_score"],
            average_score=metrics["average_score"],
            position=positions.get(student.id),
            score_ratio=getattr(batch, "score_ratio", "60:40") or "60:40",
            passed_subjects=metrics["passed_subjects"],
            failed_subjects=metrics["failed_subjects"],
            principal_comment=summary.principal_comment,
            result_date=batch.published_at or batch.created_at,
            subjects=subjects,
        )
