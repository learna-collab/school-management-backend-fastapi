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
