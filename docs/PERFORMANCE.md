# Performance and scalability work

## Changes in this optimization pass

The work is intentionally incremental. Existing API routes, module import paths, response shapes, score calculations, school-specific data rules, and historic record identifiers are retained.

### Query count and data fetching

- **Student promotion:** replaced per-student target-session existence queries with one source-roster query and one target-ID query, then adds missing enrolments together.
- **Finance ledger:** changed the per-journal-entry line lookup (N+1) into a paginated entry query plus one query for all lines on the page.
- **Trial balance:** changed per-account journal-line reads into a grouped SQL aggregate and merges those totals with active accounts, retaining zero-balance accounts.
- **Journal posting:** validates all referenced account IDs in one query instead of one lookup per journal line.
- **Result batch cleanup:** uses set-based SQL deletes for approvals, summaries, and records instead of selecting ORM objects and deleting them one by one.
- **Academic setup:** loads existing template/custom classes and subjects in batches; creates new rows together and flushes once per group, while retaining matching rules and IDs. Subject assignment validation also fetches all selected subject IDs in one query.
- **Active academic period:** loads the current session and term with one joined query; service paths that need both now make one round trip.
- **Attendance dashboard:** returns present/absent/late counts from one grouped query.
- **CBT student exam list:** loads attempt counts and best submitted scores for every visible exam with one grouped query, rather than one query per exam. Deleting an official assessment also fetches replacement attempts for all affected students in one query.
- **Marketplace settlement:** locks all existing vendor wallets for a checkout in one deterministically ordered query and creates any missing wallets together before applying the individual order credits.
- **Blog attachments:** creates and removes attachment rows in batches while retaining the existing rule that Cloudinary files are deleted only after the database transaction commits.
- **Finance dashboard:** retrieves invoice, payment, expense, payroll, and outstanding-fee aggregates using one statement with scalar aggregate subqueries.
- **Teacher class cards:** computes the student and subject counts in correlated aggregate subqueries rather than fetching assignment rows per class.
- **Gallery operations:** cover reset is one SQL update; image reorder commits once for the batch; display-order lookup uses `MAX` instead of loading the gallery to count it.

### Database indexes

Revision `b5ad920e17c4` adds composite indexes for:

- Current class rosters by school/class/session/current state.
- Result batches by school/class/academic period/creation time.
- Result summaries by batch/position.
- Attendance counts by student/status.
- Finance invoices, payments, journal entries, journal lines, expenses, and payroll queries.

Always inspect query plans and write volume before adding more indexes: each index improves some reads but adds storage and write overhead.

### Request throughput and event-loop responsiveness

- The async engine now uses bounded, configurable connection pooling with pre-ping, recycling and LIFO checkout.
- Gzip compression is enabled for sufficiently large API responses.
- The synchronous Cloudinary SDK and report-card PDF rendering are moved off the event loop using Starlette's thread pool.
- The database engine is disposed during application shutdown.

### Runtime configuration

See the pool/GZip settings in the root README. The pool values apply per Uvicorn worker; do not copy defaults blindly to a multi-worker deployment.

## Validation performed in this workspace

- Python `compileall` across app, scripts and Alembic migration files.
- Static scan of migration revision ancestry and single-head configuration.
- Query-level regression tests for bounded query counts in finance ledger/trial balance and batched academic lookups.
- ZIP/archive integrity validation.

## What still requires staging or production-like validation

No production database or representative traffic was available in this workspace. Before production rollout, run:

1. `uv run alembic upgrade head` against a recent database backup in staging.
2. Existing application/API regression tests (the uploaded codebase did not contain an existing test suite).
3. Query plan checks with `EXPLAIN (ANALYZE, BUFFERS)` for the new indexes and the hottest endpoints.
4. A load test with representative class sizes, result grids, attendance volumes, and finance ledger pagination.
5. Connection-pool monitoring under the actual number of Uvicorn workers.

The migration adds indexes only; it does not modify or delete business records.

### Deliberately retained operations

Not every loop is an N+1 defect. A few write paths retain per-record validation or locking because their current contracts depend on partial-success behavior, conflict isolation, or row-level inventory/payment safety. Examples include resilient bulk registration/import flows and checkout/cart mutations. CBT assessment replacement attempts are fetched in one batch, while each affected student's result synchronization remains isolated to preserve its existing calculation and status rules. These should only be consolidated further after dedicated transaction/concurrency tests.

### Production tuning checklist

- Measure route p50/p95/p99 latency and database time before and after deployment.
- Use PostgreSQL `EXPLAIN (ANALYZE, BUFFERS)` on representative tenant-sized data to confirm the composite indexes are selected.
- Observe connection checkout wait and total connections across all API workers before changing pool defaults.
- Load-test concurrent result entry, CBT attempts, payment callbacks, attendance entry, and paginated finance reports.
- Review slow-query logs and add indexes only where the query plan and write overhead justify them.
