# Backend architecture and engineering conventions

## Preserve stable module boundaries

The backend already uses a workable layered architecture. This optimization retains existing paths and route names rather than performing a mass file move that could break imports or deployment scripts.

- **API (`app/api/v1`)**: authenticate/authorize, validate request schemas, call a service, and translate results to HTTP responses. Do not embed multi-step business workflows or loops of database queries in route handlers.
- **Services (`app/services`)**: own use cases, validation that spans multiple records, transaction boundaries, and calls between repositories or external providers. Keep response formats and business rules stable.
- **Repositories (`app/repositories`)**: own SQLAlchemy `select`, `update`, `delete`, eager-loading options, pagination, and database-specific query optimization. Return ORM entities or narrowly defined projections.
- **Models (`app/models`)**: own persistence schema, relationships, constraints, and indexes. Avoid business workflows in model definitions.
- **Schemas (`app/schemas`)**: own API input/output validation. Treat existing schema fields and response structures as public contracts.
- **Core (`app/core`)**: application configuration, security and dependency wiring.

## Database session and transaction rules

1. Use the request-scoped `AsyncSession` supplied by `get_db`; do not create an engine or session per row/request.
2. A single `AsyncSession` must not be used concurrently with `asyncio.gather`. If independent work must run concurrently, use independent sessions and preserve transaction semantics.
3. Service methods should group related writes into one transaction. Repositories should generally `flush()` when generated IDs are needed and should not commit independently unless that behavior is an established part of the use case.
4. Never swallow database exceptions and continue with a partially failed transaction. Roll back before reusing a failed session.
5. Scope tenant data by `school_id` at the repository query boundary, including joins and bulk updates/deletes.

## Query conventions

- Avoid SQL inside loops. Fetch related IDs/rows with `IN (...)`, build maps in memory, then use `add_all`, bulk `UPDATE`, or set-based `DELETE` where semantics allow.
- Page collection endpoints. Set an intentional maximum at the API contract level, not as an undocumented repository behavior change.
- Use `selectinload` for collections and `joinedload` for small many-to-one/one-to-one relationships. Do not lazy-load relationships from async serialization paths.
- Select only the columns needed for aggregate/report queries; use SQL `COUNT`, `SUM`, `GROUP BY`, and correlated subqueries rather than loading every row into Python.
- Add indexes based on observed `WHERE`, `JOIN`, and `ORDER BY` patterns. Confirm with PostgreSQL `EXPLAIN (ANALYZE, BUFFERS)` before adding speculative indexes.
- Preserve stable ordering when pagination is used. Add a unique tie-breaker to orderings where rows can share the same timestamp or sort key.

## External and CPU-bound work

- Do not run blocking SDK, network, file parsing, image, or PDF operations directly on the asyncio event loop. Use async clients where available, otherwise use a bounded thread pool.
- Do not hold database locks or an open transaction while making slow third-party network calls unless the operation requires it.
- Apply upload size limits, timeouts, retries with backoff, and idempotency controls at the external-integration boundary.

## API and compatibility policy

- Keep route paths, request/response schemas, grading calculations, academic-period rules, tenant scopes, and existing status transitions stable during performance work.
- Treat changes to row inclusion/filtering as business-rule changes and test them separately.
- Preserve historical records referenced by results, attendance, finance, and audit history.
- Use reversible Alembic migrations for schema/index changes. Do not edit a deployed migration after it has been applied; add a new corrective revision instead.

## Observability and scaling

- Keep SQL parameter logging disabled in production unless a secure diagnostic session is active.
- Track request latency by route, database query duration/count, pool checkout wait, error rates, worker memory, and PostgreSQL slow queries.
- Configure pool sizes per process and account for the total number of app workers and background workers.
- Use staging load tests with representative school sizes before increasing worker or pool counts.
