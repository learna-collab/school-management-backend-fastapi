# Teacher Results Assessment Subject Visibility Fix

## What was corrected

- The teacher subject endpoint now returns the union of subjects assigned to the class (`ClassSubject`) and subjects assigned directly to the teacher for that class (`TeacherClassSubject`). This supports both the current class curriculum mapping and older/direct teacher assignment records.
- Subjects are de-duplicated by subject ID, restricted to the teacher's school, and sorted alphabetically.
- When opening an existing result batch in view mode, the frontend now fetches the class's current subject list and merges it with subjects already represented by saved result records.
- The result grid initializes empty score cells for class subjects that do not yet have saved records, so those subjects remain visible rather than disappearing from the assessment view.

## Files changed

- Backend: `backend/app/services/teacher_service.py`
- Frontend: `lerna-official/app/hooks/useResultWorkspace.ts`

No database migration or reseeding is required.
