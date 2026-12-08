# Teacher Results Subject Count and Curriculum Alignment Fix

## Source of truth

- The current Academic Setup `ClassSubject` mappings are authoritative for the teacher result subject list whenever that class has configured mappings.
- Historical/direct `TeacherClassSubject` assignments are no longer unioned with a configured class curriculum. These legacy rows can remain in storage without creating extra result tabs.
- For older classes that have no class-wide subject mappings, the teacher-specific assignment table remains a compatibility fallback.
- Subject IDs are de-duplicated by normalized display name, and repository ordering makes the selected ID deterministic.

## Existing result batches

- In edit and view modes, the frontend initializes its subject grid from the current class curriculum only.
- Historical result rows are mapped onto a configured subject when their ID or normalized name matches.
- Orphaned or no-longer-configured historical rows are not allowed to introduce additional tabs/columns. Historical database records are retained.

## Save protection

- Backend result writes verify submitted subject IDs against the current class curriculum.
- A stale or manually submitted subject outside the configured curriculum is rejected with HTTP `409` and a message asking the teacher to reload the result page.
- The same validation applies to new submissions, draft saves, and draft updates because they share the result batch save path.

## Verification

- Simulated a class with 9 current Academic Setup subjects and 11 teacher-specific assignment rows: teacher subject endpoint returns exactly 9.
- Verified an out-of-curriculum subject ID is rejected during result save validation.
- Verified classes without `ClassSubject` mappings retain the legacy teacher-assignment fallback.
- Python backend compilation and TypeScript transpilation of the updated result workspace passed.

No database migration is required.
