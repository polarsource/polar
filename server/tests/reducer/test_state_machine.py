import os
import uuid
from collections.abc import Awaitable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal, Protocol

import anyio
import pytest
import time_machine
from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import (
    RuleBasedStateMachine,
    invariant,
    precondition,
    rule,
    run_state_machine_as_test,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSessionTransaction

from polar.meter.aggregation import (
    Aggregation,
    AggregationFunction,
    LastAggregation,
    PropertyAggregation,
    UniqueAggregation,
    hash_unique_value,
)
from polar.models import Customer, Event, Organization, Reducer, ReducerBucket
from polar.postgres import AsyncSession
from polar.redis import Redis
from polar.reducer import buckets as reducer_buckets
from polar.reducer.bucket_repository import ReducerBucketRepository
from polar.reducer.helpers import get_reducer_identities
from polar.reducer.service import REDUCER_BUCKET_SIZE
from polar.reducer.service import reducer as reducer_service
from polar.reducer.types import UsageSummary
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import (
    METER_TEST_EVENT,
    create_customer,
    create_event,
    create_meter,
    create_order,
    create_reducer,
)


class _AsyncRunner(Protocol):
    def __call__[T](self, awaitable: Awaitable[T]) -> T: ...


AggMode = Literal["numeric", "unique", "last"]

SLOT_BASE = datetime(2026, 10, 7, 12, 0, tzinfo=UTC)
SLOT_SIZE = 2
TICK_DURATION = REDUCER_BUCKET_SIZE // SLOT_SIZE  # 2m30s per logical tick
NUM_SLOTS = 2
HORIZON = NUM_SLOTS * SLOT_SIZE  # 4 ticks -> [12:00, 12:10)
MAX_TIME = 5
MAX_EVENTS = 4
VALUES = (1, 2)
NONE_VAL = -999
ORDER_NAMES = ("o1", "o2")

_HASH_TO_VAL: dict[uuid.UUID, int] = {
    h: v for v in VALUES if (h := hash_unique_value(v)) is not None
}


def _tick_dt(tick: int) -> datetime:
    return SLOT_BASE + tick * TICK_DURATION


def _dt_to_tick(dt: datetime) -> int:
    delta = dt - SLOT_BASE
    assert delta % TICK_DURATION == timedelta(0)
    return int(delta // TICK_DURATION)


def _slot_start_tick(tick: int) -> int:
    return (tick // SLOT_SIZE) * SLOT_SIZE


def _aggregation_for_mode(mode: AggMode) -> Aggregation:
    if mode == "numeric":
        return PropertyAggregation(func=AggregationFunction.sum, property="val")
    if mode == "unique":
        return UniqueAggregation(property="val")
    return LastAggregation(property="val")


def _empty_summary(mode: AggMode) -> dict[str, Any]:
    if mode == "numeric":
        return {"count": 0, "sum": 0, "min": NONE_VAL, "max": NONE_VAL}
    if mode == "unique":
        return {"count": 0, "hashes": frozenset()}
    return {"count": 0, "last": NONE_VAL, "last_at": -1}


def _summary_from_bucket(mode: AggMode, bucket: ReducerBucket) -> dict[str, Any]:
    if mode == "numeric":
        return {
            "count": bucket.count,
            "sum": int(bucket.sum),
            "min": NONE_VAL if bucket.min is None else int(bucket.min),
            "max": NONE_VAL if bucket.max is None else int(bucket.max),
        }
    if mode == "unique":
        return {
            "count": bucket.count,
            "hashes": frozenset(
                _HASH_TO_VAL[h] for h in (bucket.hashes or ()) if h is not None
            ),
        }
    return {
        "count": bucket.count,
        "last": NONE_VAL if bucket.last is None else int(bucket.last),
        "last_at": -1 if bucket.last_at is None else _dt_to_tick(bucket.last_at),
    }


def _summary_from_usage(mode: AggMode, summary: UsageSummary) -> dict[str, Any]:
    if mode == "numeric":
        return {
            "count": summary.count,
            "sum": int(summary.total),
            "min": NONE_VAL if summary.minimum is None else int(summary.minimum),
            "max": NONE_VAL if summary.maximum is None else int(summary.maximum),
        }
    if mode == "unique":
        return {
            "count": summary.count,
            "hashes": frozenset(_HASH_TO_VAL[h] for h in summary.unique_hashes),
        }
    return {
        "count": summary.count,
        "last": NONE_VAL if summary.last is None else int(summary.last),
        "last_at": -1 if summary.last_at is None else _dt_to_tick(summary.last_at),
    }


def _merge_bucket_summaries(
    mode: AggMode, buckets: list[ReducerBucket]
) -> dict[str, Any]:
    if not buckets:
        return _empty_summary(mode)
    total_count = sum(b.count for b in buckets)
    if mode == "numeric":
        mins = [int(b.min) for b in buckets if b.min is not None]
        maxs = [int(b.max) for b in buckets if b.max is not None]
        return {
            "count": total_count,
            "sum": sum(int(b.sum) for b in buckets),
            "min": min(mins) if mins else NONE_VAL,
            "max": max(maxs) if maxs else NONE_VAL,
        }
    if mode == "unique":
        hashes: set[int] = set()
        for b in buckets:
            for h in b.hashes or ():
                if h is not None:
                    hashes.add(_HASH_TO_VAL[h])
        return {"count": total_count, "hashes": frozenset(hashes)}
    non_empty = [b for b in buckets if b.last_at is not None]
    if not non_empty:
        return {"count": total_count, "last": NONE_VAL, "last_at": -1}
    best = max(
        non_empty,
        key=lambda b: (
            _dt_to_tick(b.last_at) if b.last_at is not None else -1,
            int(b.last) if b.last is not None else NONE_VAL,
            b.generation,
            _dt_to_tick(b.bucket_start),
        ),
    )
    return {
        "count": total_count,
        "last": NONE_VAL if best.last is None else int(best.last),
        "last_at": -1 if best.last_at is None else _dt_to_tick(best.last_at),
    }


def _aggregate_events(
    mode: AggMode, events: list[tuple[int, int, int, int, uuid.UUID]]
) -> dict[str, Any]:
    if not events:
        return _empty_summary(mode)
    if mode == "numeric":
        vals = [val for _, _, val, _, _ in events]
        return {
            "count": len(events),
            "sum": sum(vals),
            "min": min(vals),
            "max": max(vals),
        }
    if mode == "unique":
        return {
            "count": len(events),
            "hashes": frozenset(val for _, _, val, _, _ in events),
        }
    latest = max(events, key=lambda e: (e[1], e[2], e[0]))
    return {"count": len(events), "last": latest[2], "last_at": latest[1]}


@dataclass
class _OrderState:
    name: str
    order_id: uuid.UUID
    billed_summary: dict[str, Any]
    status: Literal["unused", "draft", "paid", "rolled_back"] = "unused"
    window_start: int = 0
    window_end: int = 0
    snapshot_keys: frozenset[tuple[int, int]] = frozenset()
    snapshot_bucket_ids: tuple[uuid.UUID, ...] = ()


def _format_summary(mode: AggMode, summary: dict[str, Any]) -> str:
    if mode == "numeric":
        return (
            f"[count |-> {summary['count']}, sum |-> {summary['sum']}, "
            f"min |-> {summary['min']}, max |-> {summary['max']}]"
        )
    if mode == "unique":
        hashes = ", ".join(str(v) for v in sorted(summary["hashes"]))
        return f"[count |-> {summary['count']}, hashes |-> {{{hashes}}}]"
    return (
        f"[count |-> {summary['count']}, last |-> {summary['last']}, "
        f"last_at |-> {summary['last_at']}]"
    )


def _format_tla_traces(mode: AggMode, traces: list[list[dict[str, Any]]]) -> str:
    def fmt_event(ev: dict[str, Any]) -> str:
        return (
            f"[id |-> {ev['id']}, ts |-> {ev['ts']}, val |-> {ev['val']}, "
            f"ingested_at |-> {ev['ingested_at']}]"
        )

    def fmt_bucket(b: dict[str, Any]) -> str:
        order_val = f'"{b["order_id"]}"'
        synced_val = "TRUE" if b["synced"] else "FALSE"
        summary_s = _format_summary(mode, b["summary"])
        return (
            f"[start |-> {b['start']}, end |-> {b['end']}, gen |-> {b['gen']}, "
            f"summary |-> {summary_s}, synced |-> {synced_val}, "
            f"sealed_at |-> {b['sealed_at']}, order_id |-> {order_val}]"
        )

    def fmt_order(o: dict[str, Any]) -> str:
        keys = ", ".join(f"<<{s}, {g}>>" for s, g in sorted(o["snapshot_keys"]))
        summary_s = _format_summary(mode, o["billed_summary"])
        return (
            f'[status |-> "{o["status"]}", paid_on_create |-> FALSE, '
            f"window_start |-> {o['window_start']}, window_end |-> {o['window_end']}, "
            f"snapshot_keys |-> {{{keys}}}, billed_summary |-> {summary_s}]"
        )

    formatted_traces: list[str] = []
    for trace in traces:
        states: list[str] = []
        for st_snap in trace:
            events_s = ", ".join(fmt_event(e) for e in st_snap["events"])
            synced_s = ", ".join(str(x) for x in sorted(st_snap["syncedSlots"]))
            buckets_s = ", ".join(fmt_bucket(b) for b in st_snap["buckets"])
            orders_s = " @@ ".join(
                f'"{name}" :> {fmt_order(st_snap["orders"][name])}'
                for name in ORDER_NAMES
            )
            states.append(
                "        [\n"
                f"            now |-> {st_snap['now']},\n"
                f"            wallSeq |-> {st_snap['wallSeq']},\n"
                f"            nextEventId |-> {st_snap['nextEventId']},\n"
                f"            events |-> {{{events_s}}},\n"
                "            pendingIngest |-> {},\n"
                f"            syncedSlots |-> {{{synced_s}}},\n"
                f"            buckets |-> {{{buckets_s}}},\n"
                f"            orders |-> ({orders_s})\n"
                "        ]"
            )
        formatted_traces.append("    <<\n" + ",\n".join(states) + "\n    >>")

    body = ",\n".join(formatted_traces)
    return (
        "--------------------------- MODULE TraceData ---------------------------\n"
        "EXTENDS Integers, Sequences, TLC\n\n"
        "Traces == <<\n"
        f"{body}\n"
        ">>\n"
        "=============================================================================\n"
    )


def _make_state_machine(
    *,
    mode: AggMode,
    run_async: _AsyncRunner,
    session: AsyncSession,
    save_fixture: SaveFixture,
    redis: Redis,
    organization: Organization,
    reducer: Reducer,
    customer: Customer,
    order_ids: dict[str, uuid.UUID],
    recorded_traces: list[list[dict[str, Any]]],
    fired_rules: set[str],
) -> type[RuleBasedStateMachine]:
    organization_id = organization.id
    reducer_id = reducer.id
    customer_id = customer.id

    async def _refresh_fixtures() -> None:
        await session.refresh(organization)
        await session.refresh(reducer)
        await session.refresh(customer)

    class ReducerBillingStateMachine(RuleBasedStateMachine):
        def __init__(self) -> None:
            super().__init__()
            self._savepoint: AsyncSessionTransaction = run_async(session.begin_nested())
            run_async(redis.flushdb())

            self._now = 0
            self._wall_seq = 1
            self._wall_seq_by_dt: dict[datetime, int] = {}
            self._next_event_id = 1
            # (id, ts, val, wall, uuid)
            self._events: list[tuple[int, int, int, int, uuid.UUID]] = []
            self._synced_slots: set[int] = set()
            self._orders: dict[str, _OrderState] = {
                name: _OrderState(
                    name=name,
                    order_id=oid,
                    billed_summary=_empty_summary(mode),
                )
                for name, oid in order_ids.items()
            }
            self._order_name_by_id: dict[uuid.UUID, str] = {
                oid: name for name, oid in order_ids.items()
            }
            self._sealed_history: dict[
                tuple[int, int],
                tuple[int, dict[str, Any], datetime, uuid.UUID | None],
            ] = {}
            self._trace: list[dict[str, Any]] = [self._snapshot()]

        def teardown(self) -> None:
            recorded_traces.append(self._trace)

            async def _cleanup() -> None:
                await self._savepoint.rollback()
                await _refresh_fixtures()
                await redis.flushdb()

            run_async(_cleanup())

        def _wall_dt(self) -> datetime:
            dt = _tick_dt(self._now) + timedelta(seconds=self._wall_seq)
            self._wall_seq_by_dt[dt] = self._wall_seq
            return dt

        def _fetch_buckets(self) -> list[ReducerBucket]:
            async def _query() -> list[ReducerBucket]:
                result = await session.execute(
                    select(ReducerBucket)
                    .where(
                        ReducerBucket.reducer_id == reducer_id,
                        ReducerBucket.customer_id == customer_id,
                    )
                    .order_by(ReducerBucket.bucket_start, ReducerBucket.generation)
                    .execution_options(populate_existing=True)
                )
                return list(result.scalars().all())

            return run_async(_query())

        def _snapshot(self) -> dict[str, Any]:
            db_buckets = self._fetch_buckets()
            return {
                "now": self._now,
                "wallSeq": self._wall_seq,
                "nextEventId": self._next_event_id,
                "events": [
                    {"id": eid, "ts": ts, "val": val, "ingested_at": wall}
                    for eid, ts, val, wall, _ in self._events
                ],
                "syncedSlots": set(self._synced_slots),
                "buckets": [
                    {
                        "start": _dt_to_tick(b.bucket_start),
                        "end": _dt_to_tick(b.bucket_end),
                        "gen": b.generation,
                        "summary": _summary_from_bucket(mode, b),
                        "synced": b.synced_at is not None,
                        "sealed_at": (
                            -1
                            if b.sealed_at is None
                            else self._wall_seq_by_dt[b.sealed_at]
                        ),
                        "order_id": (
                            "none"
                            if b.order_id is None
                            else self._order_name_by_id[b.order_id]
                        ),
                    }
                    for b in db_buckets
                ],
                "orders": {
                    name: {
                        "status": o.status,
                        "window_start": o.window_start,
                        "window_end": o.window_end,
                        "snapshot_keys": o.snapshot_keys,
                        "billed_summary": o.billed_summary,
                    }
                    for name, o in self._orders.items()
                },
            }

        @precondition(lambda self: self._now < MAX_TIME)
        @rule()
        def tick(self) -> None:
            self._now += 1
            fired_rules.add("tick")
            self._trace.append(self._snapshot())

        @precondition(lambda self: self._next_event_id <= MAX_EVENTS)
        @rule(data=st.data())
        def ingest_event(self, data: st.DataObject) -> None:
            ts = data.draw(
                st.integers(min_value=0, max_value=min(self._now, HORIZON - 1))
            )
            val = data.draw(st.sampled_from(VALUES))
            wall_dt = self._wall_dt()
            wall_seq = self._wall_seq
            self._wall_seq += 1

            async def _do() -> Event:
                with time_machine.travel(wall_dt, tick=False):
                    ev = await create_event(
                        save_fixture,
                        organization=organization,
                        customer=customer,
                        name=METER_TEST_EVENT,
                        timestamp=_tick_dt(ts),
                        ingested_at=wall_dt,
                        metadata={"val": val},
                    )
                    await reducer_service.rollup(session, redis, organization_id, [ev])
                    return ev

            ev = run_async(_do())
            self._events.append((self._next_event_id, ts, val, wall_seq, ev.id))
            self._next_event_id += 1
            fired_rules.add("ingest_event")
            self._trace.append(self._snapshot())

        @precondition(lambda self: _slot_start_tick(self._now) > 0)
        @rule(data=st.data())
        def sync_slot(self, data: st.DataObject) -> None:
            max_closed_idx = min(
                NUM_SLOTS - 1, _slot_start_tick(self._now) // SLOT_SIZE - 1
            )
            slot_idx = data.draw(st.integers(min_value=0, max_value=max_closed_idx))
            slot_start = slot_idx * SLOT_SIZE
            sync_dt = _tick_dt(self._now) + timedelta(seconds=self._wall_seq)

            async def _do() -> None:
                with time_machine.travel(sync_dt, tick=False):
                    await reducer_service.sync_bucket(
                        session, reducer_id, _tick_dt(slot_start), customer_id, None
                    )

            run_async(_do())
            self._synced_slots.add(slot_start)
            fired_rules.add("sync_slot")
            self._trace.append(self._snapshot())

        @precondition(lambda self: self._now > 0)
        @rule(data=st.data())
        def seal_buckets(self, data: st.DataObject) -> None:
            max_until = min(self._now, HORIZON)
            since = data.draw(st.integers(min_value=0, max_value=max_until - 1))
            until = data.draw(st.integers(min_value=since + 1, max_value=max_until))
            before = self._snapshot()["buckets"]
            wall_dt = self._wall_dt()

            async def _do() -> bool:
                sp = await session.begin_nested()
                with time_machine.travel(wall_dt, tick=False):
                    await reducer_buckets.seal_buckets(
                        session,
                        [reducer],
                        customer,
                        since=_tick_dt(since),
                        until=_tick_dt(until),
                    )
                db_buckets = await session.execute(
                    select(ReducerBucket)
                    .where(
                        ReducerBucket.reducer_id == reducer_id,
                        ReducerBucket.customer_id == customer_id,
                    )
                    .execution_options(populate_existing=True)
                )
                rows = list(db_buckets.scalars().all())
                for boundary in (since, until):
                    if boundary % SLOT_SIZE != 0 and boundary < HORIZON:
                        b_dt = _tick_dt(boundary)
                        if not any(r.bucket_start == b_dt for r in rows):
                            await sp.rollback()
                            await _refresh_fixtures()
                            return False
                await sp.commit()
                return True

            if not run_async(_do()):
                return
            after = self._snapshot()["buckets"]
            if after != before:
                self._wall_seq += 1
                fired_rules.add("seal_buckets")
                self._trace.append(self._snapshot())

        @precondition(
            lambda self: (
                self._now > 0
                and any(o.status == "unused" for o in self._orders.values())
            )
        )
        @rule(data=st.data())
        def start_order(self, data: st.DataObject) -> None:
            unused = [name for name, o in self._orders.items() if o.status == "unused"]
            order_name = data.draw(st.sampled_from(unused))
            max_until = min(self._now, HORIZON)
            since = data.draw(st.integers(min_value=0, max_value=max_until - 1))
            until = data.draw(st.integers(min_value=since + 1, max_value=max_until))
            order_state = self._orders[order_name]
            wall_dt = self._wall_dt()

            async def _do() -> (
                tuple[dict[str, Any], list[uuid.UUID], frozenset[tuple[int, int]]]
                | None
            ):
                sp = await session.begin_nested()
                with time_machine.travel(wall_dt, tick=False):
                    await reducer_buckets.seal_buckets(
                        session,
                        [reducer],
                        customer,
                        since=_tick_dt(since),
                        until=_tick_dt(until),
                    )
                    rows = list(
                        (
                            await session.execute(
                                select(ReducerBucket)
                                .where(
                                    ReducerBucket.reducer_id == reducer_id,
                                    ReducerBucket.customer_id == customer_id,
                                )
                                .execution_options(populate_existing=True)
                            )
                        )
                        .scalars()
                        .all()
                    )
                    for boundary in (since, until):
                        if boundary % SLOT_SIZE != 0 and boundary < HORIZON:
                            b_dt = _tick_dt(boundary)
                            if not any(r.bucket_start == b_dt for r in rows):
                                await sp.rollback()
                                await _refresh_fixtures()
                                return None
                    repository = ReducerBucketRepository.from_session(session)
                    identities = get_reducer_identities(reducer.kind, customer)
                    bucket_ids, summary = await repository.get_unbilled_totals(
                        reducer,
                        identities,
                        since=_tick_dt(since),
                        until=_tick_dt(until),
                    )
                await sp.commit()
                id_set = set(bucket_ids)
                keys = frozenset(
                    (_dt_to_tick(r.bucket_start), r.generation)
                    for r in rows
                    if r.id in id_set
                )
                return _summary_from_usage(mode, summary), bucket_ids, keys

            res = run_async(_do())
            if res is None:
                return
            summary_dict, bucket_ids, keys = res
            self._wall_seq += 1
            order_state.status = "draft"
            order_state.window_start = since
            order_state.window_end = until
            order_state.snapshot_bucket_ids = tuple(bucket_ids)
            order_state.snapshot_keys = keys
            order_state.billed_summary = summary_dict
            fired_rules.add("start_order")
            self._trace.append(self._snapshot())

        @precondition(
            lambda self: any(o.status == "draft" for o in self._orders.values())
        )
        @rule(data=st.data())
        def finalize_order(self, data: st.DataObject) -> None:
            drafts = [name for name, o in self._orders.items() if o.status == "draft"]
            order_name = data.draw(st.sampled_from(drafts))
            order_state = self._orders[order_name]
            wall_dt = _tick_dt(self._now) + timedelta(seconds=self._wall_seq)

            async def _do() -> bool:
                sp = await session.begin_nested()
                with time_machine.travel(wall_dt, tick=False):
                    billed = await reducer_service.mark_as_billed(
                        session,
                        list(order_state.snapshot_bucket_ids),
                        order_id=order_state.order_id,
                    )
                if billed != len(order_state.snapshot_bucket_ids):
                    await sp.rollback()
                    await _refresh_fixtures()
                    return False
                await sp.commit()
                return True

            if run_async(_do()):
                order_state.status = "paid"
            else:
                order_state.status = "rolled_back"
            fired_rules.add("finalize_order")
            self._trace.append(self._snapshot())

        @invariant()
        def check_postgres_invariants(self) -> None:
            db_buckets = self._fetch_buckets()

            # 1. Unique (bucket_start, generation), valid bounds, contiguous generations.
            by_key: dict[tuple[int, int], ReducerBucket] = {}
            by_start: dict[int, list[ReducerBucket]] = {}
            for b in db_buckets:
                start = _dt_to_tick(b.bucket_start)
                end = _dt_to_tick(b.bucket_end)
                assert 0 <= start < end <= HORIZON
                assert _slot_start_tick(start) == _slot_start_tick(end - 1)
                assert b.generation >= 1
                assert b.count >= 0
                if b.order_id is not None:
                    assert b.sealed_at is not None
                key = (start, b.generation)
                assert key not in by_key
                by_key[key] = b
                by_start.setdefault(start, []).append(b)

            for start, gens in by_start.items():
                ends = {_dt_to_tick(b.bucket_end) for b in gens}
                assert len(ends) == 1
                gens_sorted = sorted(gens, key=lambda b: b.generation)
                assert [b.generation for b in gens_sorted] == list(
                    range(1, len(gens_sorted) + 1)
                )
                for earlier in gens_sorted[:-1]:
                    assert earlier.sealed_at is not None

            # 2. SlotPartition: every tick in each slot belongs to exactly one interval.
            for slot_idx in range(NUM_SLOTS):
                slot_start = slot_idx * SLOT_SIZE
                in_slot = [
                    b
                    for b in db_buckets
                    if slot_start
                    <= _dt_to_tick(b.bucket_start)
                    < slot_start + SLOT_SIZE
                ]
                intervals = (
                    {
                        (_dt_to_tick(b.bucket_start), _dt_to_tick(b.bucket_end))
                        for b in in_slot
                    }
                    if in_slot
                    else {(slot_start, slot_start + SLOT_SIZE)}
                )
                for t in range(slot_start, slot_start + SLOT_SIZE):
                    covering = [iv for iv in intervals if iv[0] <= t < iv[1]]
                    assert len(covering) == 1

            # 3. SealedImmutable: once sealed, (end, summary, sealed_at) and order_id never change.
            for key, (
                prev_end,
                prev_summary,
                prev_sealed,
                prev_order,
            ) in self._sealed_history.items():
                assert key in by_key
                cur = by_key[key]
                assert _dt_to_tick(cur.bucket_end) == prev_end
                assert _summary_from_bucket(mode, cur) == prev_summary
                assert cur.sealed_at == prev_sealed
                if prev_order is not None:
                    assert cur.order_id == prev_order

            for key, b in by_key.items():
                if b.sealed_at is not None:
                    self._sealed_history[key] = (
                        _dt_to_tick(b.bucket_end),
                        _summary_from_bucket(mode, b),
                        b.sealed_at,
                        b.order_id,
                    )

            # 4. NoDoubleBilling.
            paid = [o for o in self._orders.values() if o.status == "paid"]
            for i, o1 in enumerate(paid):
                for o2 in paid[i + 1 :]:
                    assert o1.snapshot_keys.isdisjoint(o2.snapshot_keys)
                owned = [b for b in db_buckets if b.order_id == o1.order_id]
                assert o1.billed_summary == _merge_bucket_summaries(mode, owned)

            # 5. SlotSummaryExactness for synced closed slots.
            for slot_start in self._synced_slots:
                slot_buckets = [
                    b
                    for b in db_buckets
                    if _slot_start_tick(_dt_to_tick(b.bucket_start)) == slot_start
                ]
                slot_events = [
                    ev for ev in self._events if _slot_start_tick(ev[1]) == slot_start
                ]
                assert _merge_bucket_summaries(mode, slot_buckets) == _aggregate_events(
                    mode, slot_events
                )

            # 6. NoPhantomUsage.
            total_paid_count = sum(o.billed_summary["count"] for o in paid)
            unbilled_count = sum(b.count for b in db_buckets if b.order_id is None)
            assert total_paid_count + unbilled_count <= len(self._events)

    return ReducerBillingStateMachine


async def _await[T](awaitable: Awaitable[T]) -> T:
    return await awaitable


def _run_from_thread[T](awaitable: Awaitable[T]) -> T:
    return anyio.from_thread.run(_await, awaitable)


@pytest.mark.anyio
@pytest.mark.parametrize("agg_mode", ["numeric", "unique", "last"])
async def test_reducer_billing_state_machine(
    agg_mode: AggMode,
    save_fixture: SaveFixture,
    session: AsyncSession,
    redis: Redis,
    organization: Organization,
) -> None:
    aggregation = _aggregation_for_mode(agg_mode)
    meter = await create_meter(
        save_fixture, organization=organization, aggregation=aggregation
    )
    reducer = await create_reducer(
        save_fixture,
        organization=organization,
        meters=[meter],
    )
    customer = await create_customer(save_fixture, organization=organization)
    orders = {
        name: (await create_order(save_fixture, customer=customer)).id
        for name in ORDER_NAMES
    }
    recorded_traces: list[list[dict[str, Any]]] = []
    fired_rules: set[str] = set()

    machine_cls = _make_state_machine(
        mode=agg_mode,
        run_async=_run_from_thread,
        session=session,
        save_fixture=save_fixture,
        redis=redis,
        organization=organization,
        reducer=reducer,
        customer=customer,
        order_ids=orders,
        recorded_traces=recorded_traces,
        fired_rules=fired_rules,
    )

    await anyio.to_thread.run_sync(
        lambda: run_state_machine_as_test(
            machine_cls,
            settings=settings(
                derandomize=True,
                deadline=None,
                max_examples=20,
                stateful_step_count=15,
            ),
        )
    )

    assert fired_rules == {
        "tick",
        "ingest_event",
        "sync_slot",
        "seal_buckets",
        "start_order",
        "finalize_order",
    }

    if trace_dir := os.environ.get("POLAR_DUMP_TLA_TRACE_DIR"):
        Path(trace_dir, f"{agg_mode}.tla").write_text(
            _format_tla_traces(agg_mode, recorded_traces)
        )
