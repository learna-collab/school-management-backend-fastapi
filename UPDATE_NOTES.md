# Lerna School Management – Safe Update Notes

## Included changes

- Igbo is included in the Nursery, Primary and Secondary academic templates.
- The academic template seeder also adds an Igbo subject mapping to already-created school classes. The operation is idempotent and does not rebuild classes or remove existing academic records.
- Excel student and teacher imports normalize native Excel dates and common date strings before Pydantic validation. Ambiguous slash-separated dates are interpreted day-first (DD/MM/YYYY), consistent with the Nigerian date convention. ISO dates remain ISO.
- School admins can delete exams from the exam-card actions whether the exam is published or still a draft. The delete endpoint is scoped to the authenticated school. If an official published exam has attempts, non-published term results are recalculated from the remaining official assessments; already-published term results remain immutable.
- Student and teacher delete actions deactivate accounts rather than hard-delete database rows. Inactive accounts are removed from active school directories and class pickers; existing attendance, result, enrollment, fee, lesson and assignment history is retained. The existing authentication dependency rejects inactive accounts.
- Subject deletion is blocked when the subject is referenced by CBT exams or result records, preventing cascading loss of examination history. The existing frontend subject delete action remains available for safe deletions.

## Apply the Igbo update to the existing database

After deploying/copying the backend code and ensuring the backend environment points to the intended database, run this once from the backend project directory:

```bash
uv run python -m app.db.seeders.seed
```

The seeder is safe to rerun. It creates missing template subjects/mappings and attaches Igbo to existing school classes without deleting existing classes, subjects, exams or results.

## Notes

- No schema migration is required for these changes.
- Back up the database before running any production data seeder.
- The updated frontend expects the updated backend API response for student CBT attempt counts and highest score.

## Follow-up update (December 2026)

- Teacher result-entry edit mode now merges the class's current subject assignments with the subjects already present in saved result records. Newly assigned subjects therefore appear for every student with blank score cells while previously entered scores remain intact.
- Class rosters used for teacher result entry exclude deactivated students. Class and dashboard student counts also exclude inactive accounts.
- The school-admin student directory now returns both active and deactivated student accounts. The existing delete action continues to deactivate; a separate permanent-removal endpoint (`DELETE /school-admin/students/{student_id}/permanent`) deactivates the account and clears its school tenant association. Student profile school association is cleared as well. Historical result, attendance, enrollment and fee records are retained to protect the audit trail. This is permanent removal from the school, not a destructive erasure of historical records or a global account purge.
- Class names are sorted alphabetically (case-insensitive) in class listing repositories. The frontend also sorts class options before rendering, including setup, teacher, admin, attendance, lesson, fee and CBT class selectors.
- Student result responses now include the result publication date and the principal/head-teacher remark. The student results page displays the academic session, term, publication date, colour-coded summary cards and grade badges.
- School admins can save an individual principal/head-teacher remark for each student after results are approved. The remark is returned in the student portal and included on the downloadable PDF report card.
- School settings now allow updating the signed-in administrator's first/last name and the principal/head-teacher display name (`contact_person`). The latter is used on report cards, with the first school administrator's account name as a fallback.
- Report cards now read the actual `School.logo_url`, display the result date and principal remark, and use a restrained blue/teal colour palette.

### Follow-up deployment notes

- No database migration is required for this follow-up. It uses existing `ResultSummary.principal_comment`, `School.contact_person`, `School.logo_url`, `User.first_name/last_name`, and `ResultBatch.published_at` fields.
- Deploy the backend and frontend packages together. The frontend settings page now calls `/school-admin/settings/admin-profile`, and the results page expects `principal_comment` and `result_date` in the student result response.
- The permanent-removal action is intentionally tenant detachment plus deactivation, not hard deletion of the user row. This avoids breaking foreign keys and keeps historical school records readable.


## Teacher results subject visibility fix

See `TEACHER_RESULTS_SUBJECT_FIX.md` in the package root. The teacher subject list now combines class curriculum mappings and direct teacher assignments; view mode also includes unscored class subjects.
