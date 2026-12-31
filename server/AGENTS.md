# Server Development Guide

Python/FastAPI backend with PostgreSQL, Redis, and S3 storage.

Run `./dev/setup-environment` and `docker compose up -d` from the workspace root.
Development settings load the root `.env` first, then `server/.env`. Environment
variables take precedence over both. Tests use `server/.env.testing`.

## Quick Commands

```bash
uv run task api          # Start API server (http://127.0.0.1:8000)
uv run task worker       # Start background worker
just test-coverage       # Run tests with coverage, serially
just test                # Parallel, no coverage — use this interactively
just lint                # Check formatting and lint rules
just lint-fix            # Auto-fix linting
just typecheck           # Type checking with mypy (app) and ty (packages)
just specs               # TLA+ model checking (server/specs/)
just specs-trace         # Verify real Postgres/Redis traces refine TLA+ specs

# Database migrations
uv run alembic revision --autogenerate -m "description"  # Create migration
uv run alembic upgrade head                              # Apply migrations
uv run task check_migrations                             # Check that the migration is fine to apply (single Alembic head, filename later, column drops are marked)
```

When rebasing a PR that adds a migration, rename the file so its `YYYY-MM-DD-HHMM` prefix is after the latest migration on the target branch (`uv run task db_reparent` only updates `down_revision`).

## Module Structure

Each module in `polar/` follows this structure:

```
polar/{module}/
├── __init__.py
├── auth.py           # Authentication dependencies
├── endpoints.py      # FastAPI route handlers
├── service.py        # Business logic (singleton)
├── repository.py     # Database queries (SQLAlchemy)
├── schemas.py        # Pydantic models
├── tasks.py          # Dramatiq background jobs
└── sorting.py        # Sort property enums
```

## Repository Pattern

**ALL database queries MUST be in repository files.**

```python
# polar/{module}/repository.py
from polar.kit.repository import (
    RepositoryBase,
    RepositorySoftDeletionMixin,
    RepositorySortingMixin,
)


class ResourceRepository(
    RepositorySortingMixin[Resource, ResourceSortProperty],
    RepositorySoftDeletionMixin[Resource],
    RepositoryBase[Resource],
):
    model = Resource

    def get_readable_statement(
        self,
        auth_subject: AuthSubject[User | Organization],
        *,
        organization_id: Sequence[UUID] | None = None,
    ) -> Select[Resource]:
        statement = self.get_base_statement()
        if is_user(auth_subject):
            statement = statement.where(
                Resource.organization_id.in_(select_accessible_org_ids(auth_subject))
            )
        elif is_organization(auth_subject):
            statement = statement.where(
                Resource.organization_id == auth_subject.subject.id
            )
        if organization_id is not None:
            statement = statement.where(Resource.organization_id.in_(organization_id))
        return statement

    async def get_by_slug(self, slug: str) -> Resource | None:
        statement = self.get_base_statement().where(Resource.slug == slug)
        return await self.get_one_or_none(statement)
```

**Always resolve a user's accessible organizations via `select_accessible_org_ids(auth_subject)`**
(`polar.authz.repository`) for subqueries, or `get_accessible_org_ids(...)`
(`polar.authz.service`) at the service layer. Use `select_user_org_ids(user_id)`
only when you need raw membership (e.g., OAuth consent) without session scope.
Never inline a `UserOrganization.user_id == auth_subject...` filter — those
helpers are the single point where session/token org-scoping is enforced, so an
inline subquery silently bypasses it. Enforced by `just lint-ast --only org-scope`.

**Key methods from base:**

- `get_base_statement()` - Returns `select(self.model)`
- `get_one(statement)` - Single result, raises if not found
- `get_one_or_none(statement)` - Single result or None (calls `.unique()` — safe with `joinedload`)
- `get_all(statement)` - All matching results (calls `.unique()` — safe with `joinedload`)
- `paginate(statement, limit, page)` - Returns (results, count)
- `paginate_has_more(statement, limit, page)` - Returns (results, has_more), no `COUNT(*)`; use on large tables
- `create(object, flush=False)` - Add to session
- `update(object, update_dict)` - Update fields
- `from_session(session)` - Factory method

**Repository methods use `self.session`, not a `session` parameter.** Once constructed via `from_session(session)`, the session lives on the instance. Don't add a `session` arg to repository methods — pass domain args only. Use `self.session.execute(...)` for raw queries (writes, refreshes), or the base helpers above for selects. Enforced by `just lint-ast` (`repository-session`).

**Subqueries must project explicit columns.** `select(Model).subquery()` re-materializes every mapped column — `deferred=True` does NOT propagate. For count subqueries, use `count_subquery(statement)` from `polar.kit.pagination`; otherwise narrow with `.with_only_columns(...)` before calling `.subquery()`. Enforced by `just lint-ast --only subquery`.

**Columns mapped on subclasses only go through `with_polymorphic`.** With single-table inheritance (`ProductPrice`), `ProductPriceMeteredUnit.meter_id` adds that subclass's discriminator filter and silently drops the sibling types. Don't work around it with `ProductPrice.__table__.c.meter_id`; query `price = with_polymorphic(ProductPrice, [ProductPriceMeteredUnit, ProductPriceMeteredTiers])` and use `price.ProductPriceMeteredUnit.meter_id`. Enforced by `just lint-ast` (`table-column`).

## Service Pattern

Services contain business logic and call repositories. Methods that only read take an
`AsyncReadSession`; methods that write take an `AsyncSession`.

```python
# polar/{module}/service.py
class ResourceService:
    async def list(
        self,
        session: AsyncReadSession,
        auth_subject: AuthSubject[User | Organization],
        *,
        pagination: PaginationParams,
        sorting: list[Sorting[ResourceSortProperty]],
        organization_id: Sequence[UUID] | None = None,
    ) -> tuple[Sequence[Resource], int]:
        repository = ResourceRepository.from_session(session)
        statement = repository.get_readable_statement(
            auth_subject, organization_id=organization_id
        )
        statement = repository.apply_sorting(statement, sorting)
        return await repository.paginate(statement, pagination.limit, pagination.page)

    async def create(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User],
        create_schema: ResourceCreate,
    ) -> Resource:
        repository = ResourceRepository.from_session(session)
        resource = await repository.create(Resource(**create_schema.model_dump()))

        enqueue_job("resource.created", resource_id=resource.id)

        return resource


resource = ResourceService()
```

**CRITICAL: Never call `session.commit()`**

- API: Session commits at end of request automatically
- Workers: Session commits at end of task automatically
- Use `session.flush()` if you need data visible before request ends

## Endpoint Pattern

Group list and reporting filters in a `QuerySchema` model, normally in the module's `schemas.py`,
then accept it as `filters: Annotated[ResourceListParams, Query()]`. Use Pydantic
`Field` for defaults, descriptions, and constraints, and reuse `MultipleQueryFilter`
for repeated values. Share models or inherit them when routes use the same filters.
Keep pagination, sorting, and `MetadataQuery` as separate dependencies. Pass typed
attributes to services rather than unpacking `model_dump()`.
Use a separate `query.py` or the existing export module if putting the model in
`schemas.py` would create an import cycle.

For a new optional filter, annotate its field with `Version(starting_from=...)` and
default it to `None`; do not duplicate the endpoint just to add a query parameter.
`QuerySchema` hides unavailable fields from OpenAPI and ignores their input before
validation. Keep parameters with `Query(include_in_schema=False)` outside the model:
FastAPI currently loses that flag when flattening model fields.
See the handbook's [API versioning guide](https://linear.app/polarsh/document/api-versioning-875f1388daeb).

```python
# polar/{module}/schemas.py
from pydantic import Field

from polar.kit.schemas import MultipleQueryFilter
from polar.kit.versioning import QuerySchema
from polar.organization.schemas import OrganizationID


class ResourceListParams(QuerySchema):
    organization_id: MultipleQueryFilter[OrganizationID] | None = Field(
        None, description="Filter by organization ID."
    )


# polar/{module}/endpoints.py
from typing import Annotated

from fastapi import Query

from polar.kit.pagination import ListResource, Pagination, PaginationParamsQuery

router = APIRouter(prefix="/resources", tags=["resources"])


@router.get("/", response_model=ListResource[ResourceSchema])
async def list_resources(
    auth_subject: auth.ResourcesRead,
    filters: Annotated[ResourceListParams, Query()],
    pagination: PaginationParamsQuery,
    sorting: sorting.ListSorting,
    session: AsyncReadSession = Depends(get_db_read_session),
) -> ListResource[ResourceSchema]:
    results, count = await resource_service.list(
        session,
        auth_subject,
        organization_id=filters.organization_id,
        pagination=pagination,
        sorting=sorting,
    )
    return ListResource(
        items=results, pagination=Pagination(page=pagination.page, total_count=count)
    )


@router.post("/", response_model=ResourceSchema, status_code=201)
async def create_resource(
    auth_subject: auth.ResourcesWrite,
    resource_create: ResourceCreate,
    session: AsyncSession = Depends(get_db_session),
) -> Resource:
    return await resource_service.create(session, auth_subject, resource_create)
```

## Authentication

The backend uses a custom auth system built on FastAPI dependency injection. The core type
is `AuthSubject[T]` — the authenticated entity, where `T` is `User`, `Organization`,
`Customer`, or `Anonymous`. An endpoint **without** an `auth_subject` dependency is public.

Credentials resolve in order — customer session token, user session cookie, then API tokens
(OAuth2, Personal Access, Organization Access) — falling back to `Anonymous`. The endpoint's
authenticator then validates the resolved subject type and its scopes. **Scopes** gate
operations: an `Authenticator` declares `required_scopes`, and access is granted if the
subject holds at least one of them.

An AI agent that signed up on its own and isn't claimed yet is an `Agent` subject (ADR-0014),
with one organization and only `UNCLAIMED_AGENT_SCOPES`. To open an endpoint to it, list
`Agent` in the authenticator's `allowed_subjects`, handle `is_agent` in the service's subject
branches, and test it with `AuthSubjectFixture(subject="agent")`.

Define per-module authenticators in the module's `auth.py`:

```python
# polar/{module}/auth.py
from polar.auth.dependencies import Authenticator
from polar.auth.models import AuthSubject
from polar.auth.scope import Scope

ResourcesRead = Annotated[
    AuthSubject[User | Organization],
    Depends(
        Authenticator(
            required_scopes={Scope.resources_read},
            allowed_subjects={User, Organization},
        )
    ),
]

ResourcesWrite = Annotated[
    AuthSubject[User],
    Depends(
        Authenticator(
            required_scopes={Scope.resources_write},
            allowed_subjects={User},
        )
    ),
]
```

For endpoints used only by the web dashboard or internal backoffice, use the predefined
dependencies from `polar/auth/dependencies.py` instead of defining your own: `WebUser`
(logged-in `AuthSubject[User]`), `WebUserOrAnonymous`, and `AdminUser` (admin privileges).

## Pydantic Schemas

```python
# polar/{module}/schemas.py
from pydantic import MISSING, Field

from polar.kit.schemas import IDSchema, Schema, TimestampedSchema
from polar.kit.versioning import Omissible


class ResourceBase(Schema):
    name: str = Field(description="Resource name")
    slug: str = Field(description="URL-friendly identifier")
    description: str | None = Field(None, description="Optional resource description")


class Resource(IDSchema, TimestampedSchema, ResourceBase):
    pass


class ResourceCreate(ResourceBase):
    pass


class ResourceUpdate(Schema):
    name: Omissible[str] = MISSING
    description: Omissible[str | None] = MISSING
```

- The read schema gets `id` from `IDSchema`; don't redeclare `id: UUID4`.
- Use `Omissible[T] = MISSING` for update fields that callers can omit. Use
  `Omissible[T | None] = MISSING` when callers can explicitly clear the value with null.
- For API versions before 2027-01, `Omissible[T]` treats explicit null as omission when
  `T` rejects null. From 2027-01 onward, those fields reject null.
- In update logic, check `value is not MISSING` for individual fields. For bulk updates,
  `model_dump()` skips `MISSING` and preserves explicit `None`. A legacy null normalized
  to `MISSING` can still appear in `model_fields_set`.
- Type fields with their enum (`status: ResourceStatus`), not `str`.
- Annotate request fields and filters that take the key of a catalog resource with
  `CatalogReference` (`polar/kit/catalog_reference.py`), e.g.
  `Annotated[str, CatalogReference("meters")]`. The TypeScript SDK types them with the keys
  of the user's config.

## Background Tasks

```python
# polar/{module}/tasks.py
from typing import Annotated

from polar.observability.task_logging import LoggableField
from polar.worker import SQLAlchemyMiddleware, TaskPriority, actor, enqueue_job


class ResourceTaskError(PolarTaskError): ...


@actor(actor_name="resource.created", priority=TaskPriority.LOW)
async def resource_created(resource_id: Annotated[UUID, LoggableField]) -> None:
    session = SQLAlchemyMiddleware.get()
    repository = ResourceRepository.from_session(session)
    resource = await repository.get_by_id(resource_id)
    if resource is None:
        raise ResourceDoesNotExist(resource_id)

    await resource_service.process(session, resource)
```

Task arguments are excluded from telemetry unless marked with
`Annotated[Type, LoggableField]`. Mark only approved operational fields, never
personal data, secrets, or arbitrary payloads. For nested dictionaries and unpacked
keyword arguments, mark individual fields on their `TypedDict` or runtime dict
class; annotations must be available at runtime. Logging paths are cached when
the actor is registered.

## Testing

Test files mirror the source layout: `polar/{module}/endpoints.py` → `tests/{module}/test_endpoints.py`.
`test_endpoints` and `test_task` are **E2E** — they exercise real behavior (DB, etc.) and don't mock
the unit under test. Reuse existing fixtures (`SaveFixture`, `AsyncSession`, …) and don't re-set data a
fixture already provides. Organize class-based — typically one class per method under test, one test per
scenario, with descriptive names.

### Service Tests (Unit)

```python
# tests/{module}/test_service.py
@pytest.mark.anyio
class TestCreate:
    @pytest.mark.auth
    async def test_valid(
        self,
        mocker: MockerFixture,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
    ) -> None:
        enqueue_job_mock = mocker.patch("polar.{module}.service.enqueue_job")

        resource = await resource_service.create(
            session, auth_subject, ResourceCreate(name="Test")
        )

        assert resource.name == "Test"
        enqueue_job_mock.assert_called_once()
```

Get an `AuthSubject` from the `@pytest.mark.auth` marker + the `auth_subject` fixture — never
hand-roll one with a local helper like `AuthSubject(user, set(), None)`. Use `@pytest.mark.auth`
(default `user`) or `@pytest.mark.auth(AuthSubjectFixture(subject="user_second"))`, take
`auth_subject: AuthSubject[User]`, and pass it straight to the service. Keep an explicit `user`
fixture param only when the body still needs it (e.g. `user.id`).

### API Tests (Integration)

```python
# tests/{module}/test_endpoints.py
@pytest.mark.anyio
class TestListResources:
    async def test_anonymous(self, client: AsyncClient) -> None:
        response = await client.get("/v1/resources/")
        assert response.status_code == 401

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_valid(self, client: AsyncClient, resource: Resource) -> None:
        response = await client.get("/v1/resources/")
        assert response.status_code == 200
        json = response.json()
        assert json["pagination"]["total_count"] == 1
```

## Conventions (enforced in review)

Cross-cutting patterns the team enforces in code review. New backend code is expected to follow them.

### Imports

Keep `import` statements at module top, never inside functions or methods. Import models from
`polar.models`, services from their module, and use FastAPI dependency injection for sessions,
repositories, and services.

### Service singletons & imports

Name the singleton the bare domain noun in its module; importers alias it with a `_service` suffix:

```python
# service.py
appeal_case = AppealCaseService()
# caller
from polar.organization_review.appeal_case import appeal_case as appeal_case_service
```

### Creating ORM objects — pass objects, not ids

Set the related ORM object, not its foreign-key id: it's type-safe and populates the relationship in-session.

```python
SupportCaseMessage(case=case, author_user=user)  # ✅
SupportCaseMessage(case_id=case.id, author_user_id=user.id)  # ❌
```

Add the `relationship()` to the model if it doesn't exist yet.

### Relationships are `lazy="raise"`

All relationships use `lazy="raise"`: accessing an unloaded one raises instead of silently emitting a query (no async lazy-load `MissingGreenlet`, no N+1). Eager-load what the request needs:

```python
select(X).options(joinedload(X.rel))  # or selectinload / contains_eager
```

(Populating a backref into an unloaded collection — e.g. `case=case` — is passive and does **not** trigger the raise.)

Exception: a relationship may always eager-load (`lazy="selectin"`/`"joined"`) when there's a legitimate reason to — typically many-to-many association tables.

### Errors → status-coded `PolarError`, not validation errors

Logical/conflict errors are `PolarError` subclasses carrying their own `status_code` (409 conflict, 404 not found; 422 is for request-payload validation only); the global exception handler renders them. Don't catch and re-raise as `PolarRequestValidationError` — that's only for request-_payload_ validation (→ 422). Declare them on the endpoint's `responses=` so the OpenAPI client gets the schema:

```python
class CaseClosedError(PolarError):
    def __init__(self) -> None:
        super().__init__("This case is closed.", 409)

@router.post(..., responses={409: {"model": CaseClosedError.schema()}})
```

Always set a proper `status_code` for errors that are normal business operations. The default (500) is still rendered correctly by the handler, **but** Sentry reports it as a hard error — so an expected conflict would page you as if it were a crash.

(Don't add a content-less `422: {"description": ...}` override — it clobbers FastAPI's default `HTTPValidationError` and breaks the generated client.)

Only declare errors the endpoint itself raises. Don't add the global authentication and permission errors (`401 Unauthorized`, `403` from the authenticator's scope check) to `responses=`: they apply to every authenticated route, so documenting them belongs in one global OpenAPI change (tracked in ENG-14), not per endpoint. This holds even if an automated reviewer asks for them.

### Endpoints return ORM models

Set `response_model` and return the ORM object; FastAPI serializes it via `from_attributes`. Don't hand-build the read schema — except when a field is _derived_ and not on the model (then `Schema.model_validate({...})`).

```python
@router.post(..., response_model=ResourceSchema)
async def create(...) -> Resource:   # ORM model, not the schema
    return await resource_service.create(...)
```

### Destructive MCP and CLI operations

Write endpoints, or request fields, that delete, revoke, archive, disable, rotate credentials or move
money must be marked with the helpers in `polar/openapi.py`: `openapi_extra=destructive()` on the
route, or `json_schema_extra=destructive_when_equals(...)` / `destructive_when_one_of(...)` on the
field that makes it destructive. `DELETE` routes already are. This sets `destructive` in
`x-tool-annotations`, which drives both the CLI confirmation prompt and the MCP `destructiveHint`.
`tests/test_openapi.py` fails until every MCP or CLI write operation is classified.
Operations that reach outside the organization, such as calling a webhook URL or emailing a customer,
are marked with `openapi_extra=open_world()`, which drives the MCP `openWorldHint`. Combine it with
`destructive()` as `openapi_extra={**destructive(), **open_world()}`.

## Tax ID Validation

When adding or modifying tax ID validators in `polar/tax/tax_id.py`:

- Keep validators minimal — no lengthy docstrings; the code should be self-explanatory.
- Follow existing patterns (e.g. `CLTINValidator`, `TRTINValidator`).
- Use the `stdnum` library when a module exists for the tax ID type.
- Add a few representative valid-format tests and only one invalid case per type — no excessive negatives.

## Formal Specifications (TLA+)

Critical billing state machines are modeled in `server/specs/` and checked in CI (`.github/workflows/specs.yaml`):

- `just specs` runs TLC exhaustively on all baseline `.cfg` files (uses local Java or Docker).
- `just specs-trace` runs the stateful Hypothesis tests (`tests/reducer/test_state_machine.py`) against Postgres and validates every recorded state transition against `ReducerBilling.tla` under TLC.
- If `Specs / trace-validation` fails on a PR touching `polar/reducer/` or `polar/billing_entry/`, either the change broke an invariant or it intentionally altered reducer semantics — in the latter case, update `server/specs/reducer_billing/ReducerBilling.tla` and re-run `just specs && just specs-trace`.

## Key Files Reference

- Repository base: `polar/kit/repository/base.py`
- Auth models: `polar/auth/models.py`
- Pagination: `polar/kit/pagination.py`
- Worker: `polar/worker/`
- Example module: `polar/organization/`
