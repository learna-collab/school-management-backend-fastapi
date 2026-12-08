# Report card and result workflow enhancements

## What changed

- Downloadable report cards use larger bold text, a high-contrast school-name header, coloured section bars, and alternating row shading.
- Attendance is included only when at least one attendance entry exists for the class/session/term. An empty attendance sheet does not trigger the section.
- School admins can enable or hide positions. The default is `true` so existing schools retain their current result display.
- School admins can upload or replace an official stamp image. PNG, JPEG, and WebP are accepted; files above 5 MB are rejected. The uploaded stamp is appended after the grading key on downloadable results.
- Same-named legacy subject records are displayed once. The teacher subject feed now also merges duplicate names coming from class-wide and legacy teacher-specific assignments, preferring the class curriculum subject ID. When duplicate result records exist, the most complete and most recently updated result record is used; historical subject and result rows are not deleted.
- Updating a teacher draft now updates the exact `batch_id` in the URL. CA and exam components that were not part of a save are preserved, and totals/grades are recalculated from the merged scores.
- Duplicate result batches are resolved by selecting the most recently updated batch rather than raising a multiple-row error.

## School-admin API

The routes are under `/api/v1/school-admin/settings`.

### Read settings

`GET /api/v1/school-admin/settings`

The response now includes `show_result_positions` and `official_stamp_url`.

### Change result-position visibility

`PUT /api/v1/school-admin/settings/result-display`

JSON body:

```json
{
  "show_result_positions": false
}
```

Set the value to `true` to display positions again. The general school-settings update also accepts the optional `show_result_positions` field.

### Upload the official stamp

`POST /api/v1/school-admin/settings/stamp`

Send `multipart/form-data` with the file field named `stamp`. The returned `official_stamp_url` is stored for subsequent downloadable results.

## Teacher result APIs

The existing routes remain unchanged:

- `GET /api/v1/teacher/subjects?class_id=<class-id>` now returns each normalized subject name once, even when it was assigned through both assignment tables.
- `POST /api/v1/teacher/results/draft` saves a draft.
- `PUT /api/v1/teacher/results/{batch_id}` updates the specified draft.

The update operation checks that the batch belongs to the teacher's school and the submitted class matches that batch.

## Database migration

Run the normal migration command after deploying the code:

```bash
alembic upgrade head
```

This adds `schools.official_stamp_url` and `schools.show_result_positions`.

## Frontend integration note

The supplied ZIP archives both contain the backend project; neither contains the frontend source. The backend endpoints and response fields are ready, but the visible admin toggle/stamp-upload controls and any teacher-page UI feedback still need to be connected in the frontend project. The two supplied archives contained the same backend codebase; no frontend source was included.
