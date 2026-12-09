# Decimal result-score support

This update adds end-to-end decimal support for CA and examination marks.

## What changed

- API request and response fields for CA marks, examination marks, and total marks now use floating-point values while retaining the existing `0–40` and `0–60` validation ranges.
- Result records persist fractional component and total scores using SQLAlchemy `Float` columns.
- Student result summary totals now retain fractional totals.
- Result-service calculations and result mappers no longer truncate marks with `int(...)`.
- The active teacher result-entry hook retains the raw numeric input string while editing, preventing a partially typed decimal such as `12.` from being converted to `12` before the teacher enters the next digit.
- API payloads convert the completed cell value to a number only when saving.
- Live score totals, stored subject totals, class/student summaries, and report-card output retain up to two decimal places. Grade thresholds remain unchanged.

## Required deployment migration

Back up the production database, deploy the backend source, and run:

```bash
uv run alembic upgrade head
```

Migration: `c2f91a7b6d40_allow_decimal_result_scores.py`

It converts the following columns from integer to double precision without changing existing whole-number values:

- `result_records.ca_score`
- `result_records.exam_score`
- `result_records.total_score`
- `result_summaries.total_score`

No migration is required for the frontend. Deploy the updated frontend and backend together.

**Rollback warning:** Downgrading this migration converts fractional scores to rounded integers. Restore a pre-migration backup rather than downgrading after decimal marks have been entered.
