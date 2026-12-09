from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

# ==========================================================
# INPUTS
# ==========================================================


class SubjectScoreInput(BaseModel):
    subject_id: UUID
    ca_score: float = Field(ge=0)
    exam_score: float = Field(ge=0)
    teacher_comment: str | None = None
    is_entered: bool = True
    ca_entered: bool = True
    exam_entered: bool = True


class StudentResultInput(BaseModel):
    student_id: UUID
    scores: list[SubjectScoreInput]


class ResultBatchCreate(BaseModel):
    class_id: UUID
    students: list[StudentResultInput]


# ==========================================================
# UPDATE RESULT
# ==========================================================


class UpdateResultRecordRequest(BaseModel):
    ca_score: float = Field(ge=0)
    exam_score: float = Field(ge=0)
    teacher_comment: str | None = None


class UpdateTeacherComment(BaseModel):
    teacher_comment: str


# ==========================================================
# SUBJECT RESPONSE
# ==========================================================


class SubjectResultResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    record_id: UUID

    subject_id: UUID
    subject_name: str

    ca_score: float
    exam_score: float

    total_score: float

    grade: str
    remark: str | None

    teacher_comment: str | None

    is_entered: bool = True
    ca_entered: bool = True
    exam_entered: bool = True


# ==========================================================
# CLASS STUDENT RESPONSE
# ==========================================================


class ClassSubjectResponse(BaseModel):
    subject_id: UUID
    subject_name: str


class ClassStudentResponse(BaseModel):
    student_id: UUID

    student_name: str

    total_score: float

    average_score: float

    position: int | None

    passed_subjects: int

    failed_subjects: int

    principal_comment: str | None = None

    subjects: list[SubjectResultResponse]


# ==========================================================
# CLASS RESULT RESPONSE
# ==========================================================


class ClassResultResponse(BaseModel):
    batch_id: UUID | None = None

    class_id: UUID
    session_id: UUID
    term_id: UUID

    status: str
    editable: bool
    score_ratio: str = "60:40"

    subjects: list[ClassSubjectResponse]

    students: list[ClassStudentResponse]


# ==========================================================
# SUBMISSION RESPONSE
# ==========================================================


class ResultSubmissionResponse(BaseModel):
    created: bool

    batch_id: UUID

    status: str

    message: str


# ==========================================================
# BATCH STATUS
# ==========================================================


class ResultBatchStatusResponse(BaseModel):
    batch_id: UUID

    status: str

    message: str


# ==========================================================
# APPROVAL HISTORY
# ==========================================================


class ApprovalHistoryItem(BaseModel):
    id: UUID

    action: str

    note: str | None

    action_by: UUID

    action_at: datetime


# ==========================================================
# STUDENT PORTAL RESPONSE
# ==========================================================


class StudentResultResponse(BaseModel):
    student_id: UUID

    student_name: str

    class_name: str

    session_name: str

    term_name: str

    total_score: float

    average_score: float

    position: int | None
    score_ratio: str = "60:40"
    show_result_positions: bool = True

    passed_subjects: int

    failed_subjects: int

    principal_comment: str | None = None
    result_date: datetime | None = None
    subjects: list[SubjectResultResponse]


class StudentResultData(BaseModel):
    student_id: UUID
    student_name: str
    class_name: str
    session_name: str
    term_name: str

    total_score: float
    average_score: float
    position: int | None

    passed_subjects: int
    failed_subjects: int
    principal_comment: str | None = None
    result_date: datetime | None = None

    subjects: list[SubjectResultResponse]


class StudentResultApiResponse(BaseModel):
    published: bool
    message: str
    data: StudentResultResponse | None = None
