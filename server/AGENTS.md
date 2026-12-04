# Server

`polar/organization/` is the reference module: copy its `auth.py` / `endpoints.py` /
`service.py` / `repository.py` / `schemas.py` / `tasks.py` layout and patterns, and mirror
it in `tests/{module}/test_*.py`. `just lint` runs `scripts/linters` (repositories own
queries, org scoping, no `session.commit()`, `lazy="raise"`, top-level imports, …); its
messages explain each rule.

## Judgment calls the linters can't make

**Data access**
- Read-only service methods take `AsyncReadSession` (endpoint: `get_db_read_session`);
  writers take `AsyncSession`.
- Scope a user's organizations with `get_accessible_org_ids(...)` in services or
  `select_accessible_org_ids(...)` in repository subqueries.
- Construct ORM objects with related objects, not ids (`Message(case=case)`, not
  `case_id=case.id`); add the `relationship()` if missing.

**Endpoints**
- An endpoint without an `auth_subject` dependency is public. Per-module authenticators
  live in `auth.py`; dashboard-only routes use `WebUser` / `WebUserOrAnonymous`, backoffice
  routes `AdminUser`. To open a route to unclaimed agents, add `Agent` to
  `allowed_subjects` and handle `is_agent` in the service (ADR-0014).
- Return the ORM object with `response_model=`; build the schema by hand only for derived
  fields.
- List filters go in a `QuerySchema` (`Annotated[Params, Query()]`), separate from
  pagination and sorting. A new optional filter on an existing route gets
  `Version(starting_from=...)` and defaults to `None`; don't duplicate the route.
- Business errors are `PolarError` subclasses with their status code (404, 409, …), never
  500 and never `PolarRequestValidationError` (422 is for payload validation). Declare
  only errors the route itself raises in `responses=`; not 401/403 from the authenticator,
  and no content-less 422 override.

**Schemas**
- Read schemas inherit `IDSchema` / `TimestampedSchema`. Update fields are
  `Omissible[T] = MISSING` (`Omissible[T | None]` when null clears); check
  `is not MISSING`. Type fields with their enum, not `str`. Fields taking a catalog key
  are `Annotated[str, CatalogReference("...")]`.

**Tasks**
- Task arguments stay out of telemetry unless annotated `LoggableField`; mark only
  operational fields, never personal data or payloads.

**Tests**
- `test_endpoints` and `test_tasks` are end-to-end: real DB, no mocking of the unit under
  test. One class per method, one test per scenario. Reuse fixtures (`save_fixture`,
  `@pytest.mark.auth`), don't re-create data they provide.

**Migrations**
- When rebasing a branch with a migration, rename it so its `YYYY-MM-DD-HHMM` prefix
  sorts after the target branch's latest (`task db_reparent` only fixes `down_revision`).

**Tax IDs** (`polar/tax/tax_id.py`): use `stdnum` when it has the type; a few valid
tests and one invalid case per type.
