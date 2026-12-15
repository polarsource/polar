from collections.abc import Collection, Mapping, Sequence
from datetime import datetime, timedelta
from itertools import batched
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import (
    ARRAY,
    ColumnElement,
    ColumnExpressionArgument,
    NotNullable,
    Select,
    String,
    Uuid,
    and_,
    any_,
    bindparam,
    case,
    cast,
    delete,
    false,
    func,
    literal,
    or_,
    select,
    text,
    tuple_,
    union_all,
    update,
)
from sqlalchemy import (
    UUID as SA_UUID,
)
from sqlalchemy.dialects.postgresql import aggregate_order_by, insert
from sqlalchemy.orm import joinedload, with_polymorphic

from polar.authz.types import AccessibleOrganizationID
from polar.kit.db.postgres import json_serializer
from polar.kit.repository import RepositoryBase, RepositoryIDMixin
from polar.kit.repository.base import Options
from polar.kit.time_queries import TimeInterval, get_timestamp_series_cte
from polar.kit.utils import generate_uuid, utc_now
from polar.models import (
    BillingEntry,
    Customer,
    Event,
    Meter,
    MeterEvent,
    MeterReducer,
    Organization,
    StagedEvent,
)
from polar.models.event import EventSource
from polar.models.product_price import (
    ProductPrice,
    ProductPriceMeteredTiers,
    ProductPriceMeteredUnit,
)

from .ingestion import IngestedEvent
from .system import SystemEvent

# Hard cap on parent_id chain depth traversed by resolve_pending_parents.
# Real chains are tens at most; this exists purely to bail out if a cycle
# (A.parent_id → B → A) ever sneaks into the data, instead of spinning until
# statement_timeout kills the worker.
_MAX_RESOLVE_DEPTH = 100

# Postgres rejects statements with more than 1664 target list entries, so the
# meters of an organization are matched in chunks well below that limit.
_METER_MATCH_CHUNK_SIZE = 500

_INSERT_STAGED_EVENTS = text(
    """
    INSERT INTO staged_events (
        id, ingested_at, timestamp, name, source, organization_id, customer_id,
        external_customer_id, member_id, external_member_id, external_id,
        pending_parent_external_id, event_type_id, user_metadata
    )
    SELECT * FROM UNNEST(
        CAST(:id AS uuid[]),
        CAST(:ingested_at AS timestamptz[]),
        CAST(:timestamp AS timestamptz[]),
        CAST(:name AS varchar[]),
        CAST(:source AS varchar[]),
        CAST(:organization_id AS uuid[]),
        CAST(:customer_id AS uuid[]),
        CAST(:external_customer_id AS varchar[]),
        CAST(:member_id AS uuid[]),
        CAST(:external_member_id AS varchar[]),
        CAST(:external_id AS varchar[]),
        CAST(:pending_parent_external_id AS varchar[]),
        CAST(:event_type_id AS uuid[]),
        CAST(:user_metadata AS jsonb[])
    )
    ON CONFLICT (organization_id, external_id) WHERE external_id IS NOT NULL
    DO NOTHING
    RETURNING id, organization_id, external_id
    """
)
_INSERT_STAGED_EVENTS_COLUMNS = frozenset(_INSERT_STAGED_EVENTS._bindparams)

_DELETE_STAGED_EVENTS_ALREADY_IN_EVENTS = text(
    """
    DELETE FROM staged_events
    USING events
    WHERE staged_events.id = ANY(CAST(:ids AS uuid[]))
    AND events.organization_id = staged_events.organization_id
    AND events.external_id = staged_events.external_id
    RETURNING staged_events.id
    """
)

_INSERT_USER_EVENTS = """
    INSERT INTO events (
        id, root_id, ingested_at, timestamp, name, source, organization_id,
        event_type_id, customer_id, external_customer_id, member_id, external_member_id,
        external_id, pending_parent_external_id, user_metadata
    )
    SELECT id, CASE WHEN pending_parent_external_id IS NULL THEN id END,
           clock_timestamp(), timestamp, COALESCE(name, :name), 'user',
           COALESCE(organization_id, :organization_id),
           COALESCE(event_type_id, :event_type_id),
           customer_id, external_customer_id, member_id, external_member_id,
           external_id, pending_parent_external_id, COALESCE(user_metadata, '{}'::jsonb)
    FROM UNNEST(
        CAST(:ids AS uuid[]),
        CAST(:timestamps AS timestamptz[]),
        CAST(:names AS varchar[]),
        CAST(:organization_ids AS uuid[]),
        CAST(:event_type_ids AS uuid[]),
        CAST(:customer_ids AS uuid[]),
        CAST(:external_customer_ids AS varchar[]),
        CAST(:member_ids AS uuid[]),
        CAST(:external_member_ids AS varchar[]),
        CAST(:external_ids AS varchar[]),
        CAST(:pending_parent_external_ids AS varchar[]),
        CAST(:metadata AS jsonb[])
    ) AS batch(id, timestamp, name, organization_id, event_type_id, customer_id,
               external_customer_id, member_id, external_member_id, external_id,
               pending_parent_external_id, user_metadata)
    ON CONFLICT (organization_id, external_id) DO NOTHING
    RETURNING id, customer_id, external_customer_id, organization_id,
              ingested_at, timestamp
"""
_INSERT_METER_ROWS = """
    INSERT INTO meter_events (
        meter_id, event_id, customer_id, external_customer_id,
        organization_id, ingested_at, timestamp
    )
    SELECT matches.meter_id, e.id, e.customer_id, e.external_customer_id,
           e.organization_id, e.ingested_at, e.timestamp
"""
_JOIN_MATCHES = """
    JOIN UNNEST(CAST(:meter_ids AS uuid[]), CAST(:event_ids AS uuid[]))
        AS matches(meter_id, event_id) ON e.id = matches.event_id
"""
_INSERT_METER_EVENTS = text(
    f"{_INSERT_METER_ROWS} FROM events e {_JOIN_MATCHES} ON CONFLICT DO NOTHING"
)
# Foreign-key checks run as AFTER triggers at the end of the statement. A
# cached sequential scan can otherwise re-read the growing events table per row.
_INDEX_FOREIGN_KEYS = """
    (SELECT set_config('enable_seqscan', 'off', true)
     WHERE current_setting('enable_seqscan') = 'on')
"""
_INSERT_WITH_METERS = text(
    f"""
    WITH inserted AS ({_INSERT_USER_EVENTS}), metered AS (
        {_INSERT_METER_ROWS} FROM inserted e {_JOIN_MATCHES}
    )
    SELECT ARRAY(SELECT id FROM inserted), {_INDEX_FOREIGN_KEYS}
    """
)
_INSERT_WITH_SHARED_METERS = text(
    f"""
    WITH inserted AS ({_INSERT_USER_EVENTS}), metered AS (
        {_INSERT_METER_ROWS} FROM inserted e
        CROSS JOIN UNNEST(CAST(:meter_ids AS uuid[])) AS matches(meter_id)
    )
    SELECT ARRAY(SELECT id FROM inserted), {_INDEX_FOREIGN_KEYS}
    """
)


def _optional_array[T](values: list[T | None]) -> list[T | None] | None:
    return None if all(value is None for value in values) else values


def _is_meter_reset(
    organization_id: UUID | ColumnElement[UUID],
    customer_id: UUID | ColumnElement[UUID],
    meter_id: str | ColumnElement[str],
) -> ColumnElement[bool]:
    return and_(
        Event.organization_id == organization_id,
        Event.customer_id == customer_id,
        Event.source == EventSource.system,
        Event.name == SystemEvent.meter_reset,
        Event.user_metadata["meter_id"].as_string() == meter_id,
    )


class EventRepository(RepositoryBase[Event], RepositoryIDMixin[Event, UUID]):
    model = Event

    def get_statement_by_org_ids(
        self, org_ids: set[AccessibleOrganizationID]
    ) -> Select[Event]:
        statement = self.get_base_statement()
        statement = statement.where(Event.organization_id.in_(org_ids))
        return statement

    async def get_recent_balance_order_exchange_rate(
        self,
        organization_id: UUID,
        presentment_currency: str,
        *,
        before: datetime,
    ) -> float | None:
        # Cap how far back we'll reach. A months-old FX rate doesn't represent
        # the current value of credit, so prefer "no rate" (which the readers
        # know how to fall back from) over a stale one.
        since = before - timedelta(days=30)
        statement = (
            select(Event.user_metadata["exchange_rate"].as_string())
            .where(
                Event.organization_id == organization_id,
                Event.source == EventSource.system,
                Event.name == SystemEvent.balance_order.value,
                Event.user_metadata["presentment_currency"].as_string()
                == presentment_currency,
                Event.user_metadata["exchange_rate"].is_not(None),
                Event.timestamp < before,
                Event.timestamp >= since,
            )
            .order_by(Event.timestamp.desc())
            .limit(1)
        )
        result = await self.session.execute(statement)
        value = result.scalar_one_or_none()
        return float(value) if value is not None else None

    async def insert_batch(
        self, events: Sequence[dict[str, Any]], *, render_nulls: bool = False
    ) -> tuple[Sequence[UUID], int]:
        if not events:
            return [], 0

        for event in events:
            if event.get("id") is None:
                event["id"] = generate_uuid()
            if event.get("pending_parent_external_id") is None:
                event["root_id"] = event["id"]

        # Ensure all event dicts have the same keys; add left out keys with None values.
        # We do this so SQLAlchemy bulk inserts these rows instead of doing separate
        # inserts for each event. Requires `render_nulls=True`, otherwise the None keys
        # are dropped again.
        keys = set().union(*events)
        for event in events:
            for key in keys:
                event.setdefault(key, None)

        statement = (
            insert(Event)
            .on_conflict_do_nothing(index_elements=["organization_id", "external_id"])
            .returning(Event.id)
        )
        if render_nulls:
            statement = statement.execution_options(render_nulls=True)
        result = await self.session.execute(statement, events)
        inserted_ids = [row[0] for row in result.all()]

        duplicates_count = len(events) - len(inserted_ids)

        return inserted_ids, duplicates_count

    async def insert_staged_batch(
        self, events: Sequence[dict[str, Any]]
    ) -> tuple[Sequence[UUID], int]:
        """Insert user events into `staged_events`, skipping those whose external ID
        is already in `staged_events` or `events`."""
        if not events:
            return [], 0

        unknown_columns = set().union(*events) - _INSERT_STAGED_EVENTS_COLUMNS
        if unknown_columns:
            raise ValueError(f"Unknown staged event columns: {unknown_columns}")
        ids: list[UUID] = []
        ingested_at: list[datetime] = []
        timestamps: list[datetime] = []
        names: list[str] = []
        sources: list[str] = []
        organization_ids: list[UUID] = []
        customer_ids: list[UUID | None] = []
        external_customer_ids: list[str | None] = []
        member_ids: list[UUID | None] = []
        external_member_ids: list[str | None] = []
        event_external_ids: list[str | None] = []
        pending_parent_external_ids: list[str | None] = []
        event_type_ids: list[UUID | None] = []
        user_metadata: list[str] = []
        for event in events:
            if event.get("id") is None:
                event["id"] = generate_uuid()
            ids.append(event["id"])
            ingested_at.append(event.get("ingested_at") or utc_now())
            timestamps.append(event["timestamp"])
            names.append(event["name"])
            sources.append(event["source"])
            organization_ids.append(event["organization_id"])
            customer_ids.append(event.get("customer_id"))
            external_customer_ids.append(event.get("external_customer_id"))
            member_ids.append(event.get("member_id"))
            external_member_ids.append(event.get("external_member_id"))
            event_external_ids.append(event.get("external_id"))
            pending_parent_external_ids.append(event.get("pending_parent_external_id"))
            event_type_ids.append(event.get("event_type_id"))
            user_metadata.append(json_serializer(event["user_metadata"]))

        result = await self.session.execute(
            _INSERT_STAGED_EVENTS,
            {
                "id": ids,
                "ingested_at": ingested_at,
                "timestamp": timestamps,
                "name": names,
                "source": sources,
                "organization_id": organization_ids,
                "customer_id": customer_ids,
                "external_customer_id": external_customer_ids,
                "member_id": member_ids,
                "external_member_id": external_member_ids,
                "external_id": event_external_ids,
                "pending_parent_external_id": pending_parent_external_ids,
                "event_type_id": event_type_ids,
                "user_metadata": user_metadata,
            },
        )
        inserted = result.all()

        # Drop the inserted rows whose external ID is already in `events`: the
        # unique index only catches duplicates still in `staged_events`. This is
        # its own statement after the insert because an insert racing the mover
        # on the same external ID waits for the mover to commit, and only a
        # snapshot taken after that wait sees the moved row in `events`. Only
        # this insert's own rows are checked, so the mover never blocks it.
        ids_with_external_id = [
            id for id, _, external_id in inserted if external_id is not None
        ]
        duplicate_id_set: set[UUID] = set()
        if ids_with_external_id:
            moved = await self.session.execute(
                _DELETE_STAGED_EVENTS_ALREADY_IN_EVENTS, {"ids": ids_with_external_id}
            )
            duplicate_id_set = set(moved.scalars())
        inserted_ids = [id for id, _, _ in inserted if id not in duplicate_id_set]
        return inserted_ids, len(events) - len(inserted_ids)

    @staticmethod
    def _meter_event_params(
        matches: Mapping[UUID, Sequence[UUID]],
    ) -> dict[str, list[UUID]]:
        return {
            "meter_ids": [meter_id for meter_id, ids in matches.items() for _ in ids],
            "event_ids": [id for ids in matches.values() for id in ids],
        }

    async def insert_meter_events(self, matches: Mapping[UUID, Sequence[UUID]]) -> None:
        if matches:
            await self.session.execute(
                _INSERT_METER_EVENTS, self._meter_event_params(matches)
            )

    async def insert_ingested_batch(
        self,
        events: Sequence[IngestedEvent],
        meter_matches: Mapping[UUID, Sequence[UUID]],
    ) -> Sequence[UUID]:
        if not events:
            return []
        first = events[0]
        shared_type = all(
            event.event_type_id == first.event_type_id for event in events
        )
        # UNNEST pads shorter arrays with NULL. Send the shared fields once.
        params: dict[str, Any] = {
            "name": first.name,
            "organization_id": first.organization_id,
            "event_type_id": first.event_type_id,
            "names": None if shared_type else [e.name for e in events],
            "organization_ids": None
            if shared_type
            else [e.organization_id for e in events],
            "event_type_ids": None
            if shared_type
            else [e.event_type_id for e in events],
            "ids": [e.id for e in events],
            "timestamps": [e.timestamp for e in events],
            "customer_ids": _optional_array([e.customer_id for e in events]),
            "external_customer_ids": _optional_array(
                [e.external_customer_id for e in events]
            ),
            "member_ids": _optional_array([e.member_id for e in events]),
            "external_member_ids": _optional_array(
                [e.external_member_id for e in events]
            ),
            "external_ids": _optional_array([e.external_id for e in events]),
            "pending_parent_external_ids": _optional_array(
                [e.pending_parent_external_id for e in events]
            ),
            "metadata": _optional_array(
                [
                    json_serializer(e.user_metadata) if e.user_metadata else None
                    for e in events
                ]
            ),
        }
        if all(len(ids) == len(events) for ids in meter_matches.values()):
            statement = _INSERT_WITH_SHARED_METERS
            params["meter_ids"] = list(meter_matches)
        else:
            statement = _INSERT_WITH_METERS
            params.update(self._meter_event_params(meter_matches))

        result = await self.session.execute(statement, params)
        inserted_ids, changed = result.one()
        if changed:
            await self.session.execute(text("SET LOCAL enable_seqscan = on"))
        return inserted_ids

    async def get_staged_events_backlog(self) -> tuple[int, datetime | None]:
        """Return the number of rows in `staged_events` and the oldest `ingested_at`."""
        result = await self.session.execute(
            select(func.count(), func.min(StagedEvent.ingested_at))
        )
        count, oldest_ingested_at = result.one()
        return count, oldest_ingested_at

    async def move_staged_events(self, limit: int) -> tuple[int, Sequence[UUID]]:
        """Move up to `limit` rows from `staged_events` to `events`, returning how
        many were moved and the IDs inserted into `events`."""
        claimed = (
            select(StagedEvent.id)
            .limit(limit)
            .with_for_update(skip_locked=True)
            .cte("claimed")
        )
        moved = (
            delete(StagedEvent)
            .where(StagedEvent.id.in_(select(claimed.c.id)))
            .returning(*StagedEvent.__table__.columns)
            .cte("moved")
        )
        columns = [column.name for column in StagedEvent.__table__.columns]
        inserted = (
            insert(Event)
            .from_select(
                [*columns, "root_id"],
                select(
                    *(moved.c[name] for name in columns),
                    case(
                        (moved.c.pending_parent_external_id.is_(None), moved.c.id),
                        else_=None,
                    ),
                ),
            )
            .on_conflict_do_nothing()
            .returning(Event.id)
            .cte("inserted")
        )
        statement = select(
            select(func.count()).select_from(moved).scalar_subquery(),
            select(func.array_agg(inserted.c.id)).scalar_subquery(),
        )
        result = await self.session.execute(statement)
        moved_count, inserted_ids = result.one()
        return moved_count, inserted_ids or []

    async def get_events_requiring_meter_events(
        self, event_ids: Sequence[UUID]
    ) -> Sequence[Event]:
        statement = (
            self.get_base_statement()
            .join(Event.organization)
            .where(
                Event.id.in_(event_ids),
                Organization.feature_settings["reducer_billing_enabled"]
                .as_boolean()
                .is_not(True),
            )
        )
        return await self.get_all(statement)

    async def resolve_pending_parents(
        self, inserted_ids: Sequence[UUID]
    ) -> Sequence[UUID]:
        """
        Resolve pending parents and propagate root_id for events affected by
        the just-inserted batch. Returns the IDs of events whose root_id was
        just set (chain now reaches a real root).

        All work is scoped to the batch — only edges with one side in the
        batch can be newly resolvable.

        Step 1: link parent_id wherever a pending ref now matches a parent
        row. Run as four UPDATEs to keep each plan cleanly indexed:
          1a — child in batch, parent in DB, ref by external_id
          1c — child in batch, parent in DB, ref by Polar ID (UUID)
          1b — parent in batch, child pending in DB, ref by external_id
          1d — parent in batch, child pending in DB, ref by Polar ID (UUID)

        Step 2: propagate root_id along parent_id edges with a single
        iterative UPDATE. Each round roots every event whose immediate
        parent is already rooted. Starting frontier = the batch; each
        subsequent round shifts the frontier to the events just rooted,
        so the scope stays bounded and we only touch relevant descendants.
        This covers both directions in one pass: batch events inherit
        root_id from rooted ancestors, and DB orphans inherit it from
        ancestors that just arrived in this batch.
        """
        if not inserted_ids:
            return []

        # By primary key: a filter on pending refs would make the planner scan
        # every pending row of ix_events_org_pending_parent instead.
        batch_rows = (
            await self.session.execute(
                select(
                    Event.id, Event.external_id, Event.pending_parent_external_id
                ).where(Event.id.in_(inserted_ids))
            )
        ).all()
        pending_refs: set[str] = set()
        batch_external_ids: set[str] = set()
        for _, external_id, pending_ref in batch_rows:
            if pending_ref is not None:
                pending_refs.add(pending_ref)
            if external_id is not None:
                batch_external_ids.add(external_id)

        # parent_1a, parent_1b, parent_1c, parent_1d
        # are all four ways we can resolve pending_parent_id to parent_id
        # (pointing to a internal event ID).
        if pending_refs:
            parent_1a = Event.__table__.alias("parent_1a")
            await self.session.execute(
                update(Event)
                .values(parent_id=parent_1a.c.id, pending_parent_external_id=None)
                .where(
                    Event.organization_id == parent_1a.c.organization_id,
                    Event.pending_parent_external_id == parent_1a.c.external_id,
                    Event.id.in_(inserted_ids),
                    Event.id != parent_1a.c.id,
                    # Implied by the join; makes the planner probe
                    # ix_events_org_pending_parent instead of scanning it
                    Event.pending_parent_external_id.in_(pending_refs),
                )
            )

        uuid_pending_in_batch: list[UUID] = []
        for event_id, _, pending_ref in batch_rows:
            if pending_ref is None or pending_ref.lower().startswith("urn:uuid:"):
                continue
            try:
                UUID(pending_ref)
            except ValueError, TypeError:
                continue
            uuid_pending_in_batch.append(event_id)

        if uuid_pending_in_batch:
            parent_1b = Event.__table__.alias("parent_1b")
            await self.session.execute(
                update(Event)
                .values(parent_id=parent_1b.c.id, pending_parent_external_id=None)
                .where(
                    Event.organization_id == parent_1b.c.organization_id,
                    cast(Event.pending_parent_external_id, SA_UUID) == parent_1b.c.id,
                    Event.id.in_(uuid_pending_in_batch),
                    Event.id != parent_1b.c.id,
                )
            )

        if batch_external_ids:
            parent_1c = Event.__table__.alias("parent_1c")
            await self.session.execute(
                update(Event)
                .values(parent_id=parent_1c.c.id, pending_parent_external_id=None)
                .where(
                    Event.organization_id == parent_1c.c.organization_id,
                    Event.pending_parent_external_id.is_not(None),
                    Event.pending_parent_external_id == parent_1c.c.external_id,
                    parent_1c.c.id.in_(inserted_ids),
                    Event.id != parent_1c.c.id,
                    # Implied by the join; makes the planner probe
                    # ix_events_org_pending_parent instead of scanning it
                    Event.pending_parent_external_id.in_(batch_external_ids),
                )
            )

        # Pending refs are matched against the canonical lowercase string of
        # batch ids; non-canonical (e.g. uppercase) refs won't link here, but
        # `str(uuid.uuid4())` is always lowercase and that's what callers emit.
        parent_1d = Event.__table__.alias("parent_1d")
        await self.session.execute(
            update(Event)
            .values(parent_id=parent_1d.c.id, pending_parent_external_id=None)
            .where(
                Event.organization_id == parent_1d.c.organization_id,
                Event.pending_parent_external_id.is_not(None),
                Event.pending_parent_external_id == cast(parent_1d.c.id, String),
                parent_1d.c.id.in_(inserted_ids),
                Event.id != parent_1d.c.id,
                # Implied by the cast match above; only makes the planner use
                # ix_events_org_pending_parent instead of scanning all pending rows
                Event.pending_parent_external_id.in_(
                    [str(event_id) for event_id in inserted_ids]
                ),
            )
        )

        frontier: set[UUID] = set(inserted_ids)
        newly_rooted: list[UUID] = []
        for _ in range(_MAX_RESOLVE_DEPTH):
            if not frontier:
                break
            parent_alias = Event.__table__.alias("p_root")
            result = await self.session.execute(
                update(Event)
                .values(root_id=parent_alias.c.root_id)
                .where(
                    or_(Event.id.in_(frontier), Event.parent_id.in_(frontier)),
                    Event.root_id.is_(None),
                    Event.parent_id == parent_alias.c.id,
                    parent_alias.c.root_id.is_not(None),
                )
                .returning(Event.id)
            )
            newly = [row[0] for row in result.all()]
            if not newly:
                break
            newly_rooted.extend(newly)
            frontier = set(newly)

        return newly_rooted

    async def get_stored_external_ids(
        self,
        organization_id: UUID,
        external_ids: Sequence[str],
        *,
        bucket_start: datetime,
        bucket_end: datetime,
        synced_end: datetime | None,
    ) -> set[str]:
        """The given external ids of events, stored or still staged, with a timestamp
        in the bucket, either before `synced_end` or ingested after the bucket
        closed."""
        statement = union_all(
            *(
                select(NotNullable(model.external_id)).where(
                    model.organization_id == organization_id,
                    model.external_id.in_(external_ids),
                    model.timestamp >= bucket_start,
                    model.timestamp < bucket_end,
                    or_(
                        model.timestamp < synced_end
                        if synced_end is not None
                        else false(),
                        model.ingested_at >= bucket_end,
                    ),
                )
                for model in (Event, StagedEvent)
            )
        )
        result = await self.session.execute(statement)
        return {external_id for (external_id,) in result}

    async def get_latest_polar_self_ingestion_timestamp(
        self, organization_id: UUID
    ) -> datetime | None:
        statement = select(func.max(Event.timestamp)).where(
            Event.organization_id == organization_id,
            Event.name == "event_ingestion",
        )
        result = await self.session.execute(statement)
        return result.scalar_one_or_none()

    def get_meter_resets_statement(
        self, customer: Customer, meter_id: UUID
    ) -> Select[Event]:
        return self.get_base_statement().where(
            _is_meter_reset(customer.organization_id, customer.id, str(meter_id))
        )

    async def get_latest_meter_reset_timestamps_by_customer_meter(
        self, customer_meters: Sequence[tuple[Customer, UUID]]
    ) -> dict[tuple[UUID, str], datetime]:
        """The timestamp of each customer's latest reset of each meter, by customer
        id and meter id."""
        if not customer_meters:
            return {}
        meter_id = Event.user_metadata["meter_id"].as_string()
        statement = (
            select(NotNullable(Event.customer_id), meter_id, func.max(Event.timestamp))
            .where(
                Event.organization_id
                == any_(
                    bindparam(
                        "organization_ids",
                        list(
                            {
                                customer.organization_id
                                for customer, _ in customer_meters
                            }
                        ),
                        type_=ARRAY(Uuid),
                    )
                ),
                Event.customer_id
                == any_(
                    bindparam(
                        "customer_ids",
                        list({customer.id for customer, _ in customer_meters}),
                        type_=ARRAY(Uuid),
                    )
                ),
                Event.source == EventSource.system,
                Event.name == SystemEvent.meter_reset,
            )
            .group_by(Event.customer_id, meter_id)
        )
        result = await self.session.execute(statement)
        return {
            (customer_id, reset_meter_id): timestamp
            for customer_id, reset_meter_id, timestamp in result
        }

    async def get_latest_meter_reset_timestamps(
        self,
        organization_id: UUID,
        customer_ids: Collection[UUID],
        reducer_ids: Collection[UUID],
    ) -> dict[tuple[UUID, UUID], datetime]:
        """The timestamp of each customer's latest reset of a meter of each reducer,
        by reducer id and customer id."""
        if not customer_ids:
            return {}
        statement = (
            select(
                MeterReducer.reducer_id,
                NotNullable(Event.customer_id),
                func.max(Event.timestamp),
            )
            .select_from(Event)
            .join(
                MeterReducer,
                cast(MeterReducer.meter_id, String)
                == Event.user_metadata["meter_id"].as_string(),
            )
            .where(
                Event.organization_id == organization_id,
                Event.source == EventSource.system,
                Event.name == SystemEvent.meter_reset,
                Event.customer_id.in_(customer_ids),
                MeterReducer.reducer_id.in_(reducer_ids),
            )
            .group_by(MeterReducer.reducer_id, Event.customer_id)
        )
        result = await self.session.execute(statement)
        return {
            (reducer_id, customer_id): timestamp
            for reducer_id, customer_id, timestamp in result
        }

    async def get_latest_meter_reset(
        self,
        customer: Customer,
        meter_id: UUID,
        *,
        cutoff: datetime | None = None,
    ) -> Event | None:
        statement = (
            self.get_meter_resets_statement(customer, meter_id)
            .order_by(Event.timestamp.desc())
            .limit(1)
        )
        if cutoff is not None:
            statement = statement.where(Event.timestamp < cutoff)
        return await self.get_one_or_none(statement)

    async def get_meter_credit_timestamps(
        self, customer: Customer, meter_id: UUID, *, since: datetime | None
    ) -> Sequence[datetime]:
        statement = select(Event.timestamp).where(
            Event.organization_id == customer.organization_id,
            Event.customer_id == customer.id,
            Event.is_meter_credit,
            Event.user_metadata["meter_id"].as_string() == str(meter_id),
        )
        if since is not None:
            statement = statement.where(Event.timestamp >= since)
        return (await self.session.scalars(statement)).all()

    async def has_meter_reset_ingested_after(
        self, customer: Customer, meter_id: UUID, ingested_after: datetime
    ) -> bool:
        statement = select(
            self.get_base_statement()
            .where(
                Event.customer_id == customer.id,
                Event.source == EventSource.system,
                Event.name == SystemEvent.meter_reset,
                Event.user_metadata["meter_id"].as_string() == str(meter_id),
                Event.ingested_at > ingested_after,
            )
            .exists()
        )
        result = await self.session.execute(statement)
        return result.scalar_one()

    async def get_first_user_event_timestamp(
        self, customer: Customer
    ) -> datetime | None:
        """
        Earliest `user` event timestamp for a customer, straight from Postgres.

        The comparator matches on `customer_id` and on `external_customer_id`, so this
        also covers events ingested before the customer row existed.
        """
        statement = select(func.min(Event.timestamp)).where(
            Event.organization_id == customer.organization_id,
            Event.source == EventSource.user,
            Event.customer == customer,
        )
        result = await self.session.execute(statement)
        return result.scalar_one_or_none()

    def get_customer_filter_clause(
        self,
        organization_id: UUID,
        customer_id: Collection[UUID],
        external_customer_id: Collection[str],
    ) -> ColumnElement[bool]:
        return and_(
            Event.organization_id == organization_id,
            or_(
                Event.customer_id.in_(customer_id),
                Event.external_customer_id.in_(external_customer_id),
            ),
        )

    def get_meter_clause(
        self, meter: Meter, model: type[Event | StagedEvent] = Event
    ) -> ColumnExpressionArgument[bool]:
        return and_(
            meter.filter.get_sql_clause(model),
            # Additional clauses to make sure we work on rows with the right type for aggregation
            meter.aggregation.get_sql_clause(model),
        )

    def get_meter_system_clause(self, meter: Meter) -> ColumnExpressionArgument[bool]:
        return and_(
            Event.source == EventSource.system,
            Event.name.in_((SystemEvent.meter_credited, SystemEvent.meter_reset)),
            Event.user_metadata["meter_id"].as_string() == str(meter.id),
        )

    def get_meter_statement(self, meter: Meter) -> Select[Event]:
        return self.get_base_statement().where(
            Event.organization_id == meter.organization_id,
            self.get_meter_clause(meter),
        )

    def get_staged_meter_statement(
        self,
        customer: Customer,
        meter: Meter,
        meter_reset_event: Event | None = None,
        cutoff: datetime | None = None,
    ) -> Select[StagedEvent]:
        statement = select(StagedEvent).where(
            StagedEvent.organization_id == meter.organization_id,
            StagedEvent.source == EventSource.user,
            self.get_meter_clause(meter, StagedEvent),
        )
        if customer.external_id is not None:
            statement = statement.where(
                or_(
                    StagedEvent.customer_id == customer.id,
                    StagedEvent.external_customer_id == customer.external_id,
                )
            )
        else:
            statement = statement.where(StagedEvent.customer_id == customer.id)

        if meter_reset_event is not None:
            statement = statement.where(
                StagedEvent.ingested_at
                >= min(meter_reset_event.timestamp, meter_reset_event.ingested_at)
            )

        if cutoff is not None:
            statement = statement.where(StagedEvent.timestamp < cutoff)

        return statement

    async def get_meters_matching_customers(
        self,
        event_ids: Sequence[UUID],
        meters: Sequence[Meter],
        customer_ids: Collection[UUID],
        external_customer_ids: Collection[str],
    ) -> dict[UUID, tuple[set[UUID], set[str]]]:
        """Per meter, the customers and external customers of the events it matches."""
        matches: dict[UUID, tuple[set[UUID], set[str]]] = {
            meter.id: (set(), set()) for meter in meters
        }
        meters_by_organization: dict[UUID, list[Meter]] = {}
        for meter in meters:
            meters_by_organization.setdefault(meter.organization_id, []).append(meter)

        for organization_id, organization_meters in meters_by_organization.items():
            for chunk in batched(organization_meters, _METER_MATCH_CHUNK_SIZE):
                clauses = [self.get_meter_clause(meter) for meter in chunk]
                statement = (
                    select(
                        Event.customer_id,
                        Event.external_customer_id,
                        # Label each clause: identical constant clauses (`true()` or
                        # `false()`) would otherwise be merged into a single column
                        *(
                            and_(clause).label(f"meter_{index}")
                            for index, clause in enumerate(clauses)
                        ),
                    )
                    .where(
                        Event.id.in_(event_ids),
                        Event.organization_id == organization_id,
                        or_(
                            Event.customer_id.in_(customer_ids),
                            Event.external_customer_id.in_(external_customer_ids),
                        ),
                        or_(*clauses),
                    )
                    .distinct()
                )
                for row in await self.session.execute(statement):
                    customer_id, external_customer_id = row[0], row[1]
                    for index, meter in enumerate(chunk, start=2):
                        if not row[index]:
                            continue
                        matched_customer_ids, matched_external_ids = matches[meter.id]
                        if customer_id is not None:
                            matched_customer_ids.add(customer_id)
                        if external_customer_id is not None:
                            matched_external_ids.add(external_customer_id)
        return matches

    async def get_meter_billing_page(
        self,
        meter_id: UUID,
        *,
        after_ingested_at: datetime | None,
        after_event_id: UUID | None,
        limit: int,
    ) -> Sequence[tuple[Event, Customer | None]]:
        page_statement = (
            select(
                MeterEvent.event_id,
                MeterEvent.customer_id,
                MeterEvent.external_customer_id,
                MeterEvent.organization_id,
                MeterEvent.ingested_at,
            )
            .where(MeterEvent.meter_id == meter_id)
            .order_by(MeterEvent.ingested_at.asc(), MeterEvent.event_id.asc())
            .limit(limit)
        )
        if after_ingested_at is not None:
            assert after_event_id is not None
            page_statement = page_statement.where(
                tuple_(MeterEvent.ingested_at, MeterEvent.event_id)
                > (after_ingested_at, after_event_id)
            )

        event_page = page_statement.cte("meter_billing_event_page")
        resolved_customers = (
            select(
                event_page.c.event_id,
                event_page.c.ingested_at,
                event_page.c.customer_id.label("resolved_customer_id"),
            )
            .where(event_page.c.customer_id.is_not(None))
            .union_all(
                select(
                    event_page.c.event_id,
                    event_page.c.ingested_at,
                    Customer.id.label("resolved_customer_id"),
                )
                .join(
                    Customer,
                    and_(
                        Customer.external_id == event_page.c.external_customer_id,
                        Customer.organization_id == event_page.c.organization_id,
                    ),
                )
                .where(event_page.c.customer_id.is_(None))
            )
            .cte("meter_billing_resolved_customers")
        )
        statement = (
            select(Event, Customer)
            .join(event_page, event_page.c.event_id == Event.id)
            .outerjoin(
                resolved_customers,
                resolved_customers.c.event_id == event_page.c.event_id,
            )
            .outerjoin(
                Customer, Customer.id == resolved_customers.c.resolved_customer_id
            )
            .order_by(
                event_page.c.ingested_at.asc(),
                event_page.c.event_id.asc(),
            )
        )
        result = await self.session.execute(statement)
        return [(event, customer) for event, customer in result.all()]

    def _pending_entries_clauses(
        self,
        subscription: UUID,
        price: UUID,
        *,
        cutoff: datetime,
    ) -> tuple[ColumnExpressionArgument[bool], ...]:
        return (
            BillingEntry.subscription_id == subscription,
            BillingEntry.deleted_at.is_(None),
            BillingEntry.order_item_id.is_(None),
            BillingEntry.product_price_id == price,
            BillingEntry.start_timestamp < cutoff,
            BillingEntry.created_at <= cutoff,
        )

    def get_by_pending_entries_statement(
        self,
        subscription: UUID,
        price: UUID,
        *,
        cutoff: datetime,
    ) -> Select[Event]:
        statement = (
            self.get_base_statement()
            .join(BillingEntry, Event.id == BillingEntry.event_id)
            .where(*self._pending_entries_clauses(subscription, price, cutoff=cutoff))
            .order_by(Event.ingested_at.asc())
        )
        return statement

    async def count_pending_entries(
        self,
        subscription: UUID,
        price: UUID,
        *,
        cutoff: datetime,
    ) -> int:
        """
        Count the pending billing entries for a price without joining `events`.

        There is exactly one billing entry per event, so for a `count` meter this is
        the consumed quantity. Counting the entries directly avoids fanning the scan
        out into a per-event primary-key lookup on `events`, which times out for
        high-volume subscriptions. System events (meter.credited, meter.reset) also
        produce entries and must be excluded via `count_pending_system_entries`.
        """
        statement = (
            select(func.count())
            .select_from(BillingEntry)
            .where(*self._pending_entries_clauses(subscription, price, cutoff=cutoff))
        )
        return await self.session.scalar(statement) or 0

    async def count_pending_system_entries(
        self,
        subscription: UUID,
        price: UUID,
        *,
        organization_id: UUID,
        customer_id: UUID,
        cutoff: datetime,
    ) -> int:
        """
        Count the pending billing entries backed by a system event. These are the
        complement of the consumption events a `count` meter bills;
        `count_pending_entries` minus this yields the `source='user'` count without
        scanning every entry.

        Matching on all known system event names keeps this on the
        ix_events_org_source_name_customer_id_ingested_at index, pinning customer_id
        instead of scanning every system event in the org.
        """
        statement = (
            select(func.count())
            .select_from(BillingEntry)
            .join(Event, Event.id == BillingEntry.event_id)
            .where(
                *self._pending_entries_clauses(subscription, price, cutoff=cutoff),
                Event.organization_id == organization_id,
                Event.customer_id == customer_id,
                Event.source == EventSource.system,
                Event.name.in_(tuple(SystemEvent)),
            )
        )
        return await self.session.scalar(statement) or 0

    def get_by_pending_entries_for_meter_statement(
        self,
        subscription: UUID,
        meter: UUID,
        *,
        cutoff: datetime,
    ) -> Select[Event]:
        """
        Get events for pending billing entries grouped by meter.
        Used for non-summable aggregations where we need to compute across all events
        in the period, regardless of which price was active when the event occurred.
        """
        price = with_polymorphic(
            ProductPrice, [ProductPriceMeteredUnit, ProductPriceMeteredTiers]
        )
        statement = (
            self.get_base_statement()
            .join(BillingEntry, Event.id == BillingEntry.event_id)
            .join(
                price,
                BillingEntry.product_price_id == price.id,
            )
            .where(
                price.is_metered,
                BillingEntry.subscription_id == subscription,
                BillingEntry.deleted_at.is_(None),
                BillingEntry.order_item_id.is_(None),
                price.ProductPriceMeteredUnit.meter_id == meter,
                BillingEntry.start_timestamp < cutoff,
                BillingEntry.created_at <= cutoff,
            )
            .order_by(Event.ingested_at.asc())
        )
        return statement

    def get_by_pending_meter_entries_statement(
        self, subscription: UUID, meter: UUID
    ) -> Select[Event]:
        price = with_polymorphic(
            ProductPrice, [ProductPriceMeteredUnit, ProductPriceMeteredTiers]
        )
        return (
            self.get_base_statement()
            .join(BillingEntry, Event.id == BillingEntry.event_id)
            .join(price, BillingEntry.product_price_id == price.id)
            .where(
                price.is_metered,
                BillingEntry.subscription_id == subscription,
                BillingEntry.deleted_at.is_(None),
                BillingEntry.order_item_id.is_(None),
                price.ProductPriceMeteredUnit.meter_id == meter,
                Event.source == EventSource.user,
            )
        )

    def get_eager_options(self) -> Options:
        return (joinedload(Event.customer), joinedload(Event.event_types))

    async def get_meter_credit_by_external_id(
        self,
        organization_id: UUID,
        external_id: str,
        *,
        customer_id: UUID,
        metadata: Mapping[str, Any],
    ) -> Event | None:
        statement = self.get_base_statement().where(
            Event.organization_id == organization_id,
            Event.external_id == external_id,
            Event.is_meter_credit,
            Event.customer_id == customer_id,
            Event.user_metadata == metadata,
        )
        return await self.get_one_or_none(statement)

    async def get_reversible_meter_credit(
        self, id: UUID, org_ids: set[AccessibleOrganizationID]
    ) -> Event | None:
        statement = (
            self.get_base_statement()
            .where(
                Event.id == id,
                Event.organization_id.in_(org_ids),
                Event.is_meter_credit,
                Event.user_metadata["reason"].as_string() == "manual",
                Event.user_metadata["units"].as_float() > 0,
            )
            .options(joinedload(Event.customer).joinedload(Customer.organization))
        )
        return await self.get_one_or_none(statement)

    async def get_meter_credit_reversal(self, credit: Event) -> Event | None:
        statement = (
            self.get_base_statement()
            .where(
                Event.organization_id == credit.organization_id,
                Event.customer_id == credit.customer_id,
                Event.is_meter_credit,
                Event.parent_id == credit.id,
            )
            .limit(1)
        )
        return await self.get_one_or_none(statement)

    async def get_by_id_with_eager(self, id: UUID) -> Event | None:
        statement = (
            self.get_base_statement()
            .where(Event.id == id)
            .options(*self.get_eager_options())
        )
        return await self.get_one_or_none(statement)

    async def get_by_ids_with_eager(
        self, ids: Sequence[UUID], organization_ids: Sequence[UUID]
    ) -> list[Event]:
        if not ids:
            return []
        statement = (
            self.get_base_statement()
            .where(Event.id.in_(ids), Event.organization_id.in_(organization_ids))
            .options(*self.get_eager_options())
        )
        results = await self.get_all(statement)
        order = {id: i for i, id in enumerate(ids)}
        return sorted(results, key=lambda e: order.get(e.id, 0))

    async def get_ancestors_batch(
        self, event_ids: Sequence[UUID]
    ) -> dict[UUID, list[str]]:
        if not event_ids:
            return {}

        anchor = select(
            Event.id.label("event_id"),
            Event.parent_id.label("ancestor_id"),
            literal(1).label("depth"),
        ).where(Event.id.in_(event_ids), Event.parent_id.is_not(None))

        cte = anchor.cte("ancestor_chain", recursive=True)
        parent = Event.__table__.alias("parent")
        recursive = (
            select(
                cte.c.event_id,
                parent.c.parent_id.label("ancestor_id"),
                (cte.c.depth + 1).label("depth"),
            )
            .select_from(cte.join(parent, cte.c.ancestor_id == parent.c.id))
            .where(parent.c.parent_id.is_not(None), cte.c.depth < _MAX_RESOLVE_DEPTH)
        )
        cte = cte.union_all(recursive)

        statement = select(
            cte.c.event_id,
            func.array_agg(
                aggregate_order_by(cte.c.ancestor_id, cte.c.depth.asc()),
                type_=SA_UUID(),
            ).label("ancestors"),
        ).group_by(cte.c.event_id)

        result = await self.session.execute(statement)
        return {
            row.event_id: [str(aid) for aid in row.ancestors] for row in result.all()
        }

    async def get_timestamp_series(
        self,
        start_timestamp: datetime,
        end_timestamp: datetime,
        interval: TimeInterval,
        timezone: ZoneInfo,
    ) -> list[datetime]:
        await self.session.execute(text(f"SET LOCAL TIME ZONE '{timezone.key}'"))
        cte = get_timestamp_series_cte(start_timestamp, end_timestamp, interval)
        result = await self.session.execute(select(cte.c.timestamp))
        return [row[0] for row in result.all()]
