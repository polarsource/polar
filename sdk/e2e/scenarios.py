import base64
import itertools

from polar.outpost.client import GrantsSnapshot, Snapshot
from polar.outpost.reducer import BUCKET_SIZE, Reducer, ReducerMeter, hash_unique_value

from harness import (
    BenefitRequest,
    BenefitStep,
    DisconnectStep,
    ExternalCustomerID,
    ExternalCustomerMeterRequest,
    Failure,
    GrantedBenefit,
    GrantsStep,
    IngestedStep,
    IngestStep,
    ReadStep,
    RedisStep,
    RestartStep,
    Scenario,
    ScenarioConfiguration,
    SnapshotStep,
)

BUCKET = 1791806400000000


def meter(id: str) -> ReducerMeter:
    return {"id": id, "external_id": None, "is_current": True}


def credit_reducer(meter_id: str) -> Reducer:
    return {
        "id": f"credits-{meter_id}",
        "kind": "credit",
        "meters": [meter(meter_id)],
        "filter": {
            "conjunction": "and",
            "clauses": [
                {"property": "source", "operator": "eq", "value": "system"},
                {"property": "name", "operator": "eq", "value": "meter.credited"},
                {"property": "meter_id", "operator": "eq", "value": meter_id},
            ],
        },
        "aggregation": {"func": "sum", "property": "units"},
    }


TOKENS: Reducer = {
    "id": "tokens",
    "kind": "usage",
    "meters": [meter("meter")],
    "filter": {"conjunction": "and", "clauses": []},
    "aggregation": {"func": "sum", "property": "tokens"},
}
CONFIGURATION: ScenarioConfiguration = {"reducers": [TOKENS, credit_reducer("meter")]}
_ids = itertools.count(1)
CUSTOMER: ExternalCustomerID = {"external_customer_id": "alice"}
METER: ExternalCustomerMeterRequest = {**CUSTOMER, "meter_id": "meter"}
INITIAL: Snapshot = {
    **CUSTOMER,
    "customer_id": None,
    "customer_exists": True,
    "reducer_id": "tokens",
    "cold_until": BUCKET,
    "version": BUCKET + 1,
    "count": 0,
    "sum": 0,
    "min": None,
    "max": None,
}


def credits(
    units: int, *, meter_id: str = "meter", version: int = BUCKET + 1
) -> Snapshot:
    return {
        **INITIAL,
        "reducer_id": f"credits-{meter_id}",
        "cold_until": version,
        "version": version,
        "count": 1,
        "sum": units,
        "min": units,
        "max": units,
    }


CREDITS = credits(100)
WRITERS = ("writer-1", "writer-2", "writer-3", "writer-4")
CONCURRENT_CLIENTS = (*WRITERS, "reader-1", "reader-2")


def emit(
    at: float, client: str, units: float, *, timestamp: str = "2026-10-12T12:00:00Z"
) -> IngestStep:
    return IngestStep(
        at,
        client,
        {
            "events": [
                {
                    **CUSTOMER,
                    "name": "call",
                    "external_id": f"event-{next(_ids)}",
                    "timestamp": timestamp,
                    "metadata": {"tokens": units},
                }
            ]
        },
    )


# Polar stored the events of these steps: it confirms them to a client applying a snapshot.
def ingested(at: float, *steps: IngestStep) -> IngestedStep:
    events = [event for step in steps for event in step.arguments["events"]]
    return IngestedStep(at, {"events": events})


def sealed(version_offset: int, count: int, total: int) -> Snapshot:
    return {
        **INITIAL,
        "cold_until": BUCKET + BUCKET_SIZE,
        "version": BUCKET + BUCKET_SIZE + version_offset,
        "count": count,
        "sum": total,
        "min": 7 if count else None,
        "max": 7 if count else None,
    }


def expect(
    at: float, client: str, consumed: float, *, credited: int = 100, within: float = 2
) -> ReadStep:
    return ReadStep(
        at,
        client,
        METER,
        {
            "consumed_units": consumed,
            "credited_units": credited,
            "balance": credited - consumed,
        },
        within=within,
    )


# One credit is one cent: 60 s at $0.008 a minute, 1 s, 30 s at $0.022 a minute, and $1.
FRACTIONAL_USAGE = (0.8, 1 / 75, 1.1, 100)

VISITORS: Reducer = {
    "id": "visitors",
    "kind": "usage",
    "meters": [meter("visitors")],
    "filter": {"conjunction": "and", "clauses": []},
    "aggregation": {"func": "unique", "property": "visitor"},
}


# Polar's snapshot of the visitors meter: the visitors it counted, in its unbilled buckets.
def visitors_snapshot(
    *visitors: str, events: int, cold_until: int = BUCKET, version: int = BUCKET + 1
) -> Snapshot:
    hashes = b"".join(hash_unique_value(visitor) or b"" for visitor in visitors)
    return {
        **INITIAL,
        "reducer_id": "visitors",
        "cold_until": cold_until,
        "version": version,
        "count": events,
        "unique_hashes": base64.b64encode(hashes).decode(),
    }


def visit(
    at: float, client: str, visitor: str, *, timestamp: str = "2026-10-12T12:05:00Z"
) -> IngestStep:
    return IngestStep(
        at,
        client,
        {
            "events": [
                {
                    **CUSTOMER,
                    "name": "visit",
                    "external_id": f"event-{next(_ids)}",
                    "timestamp": timestamp,
                    "metadata": {"visitor": visitor},
                }
            ]
        },
    )


def expect_visitors(
    at: float, client: str, consumed: int, *, within: float = 2
) -> ReadStep:
    return ReadStep(
        at,
        client,
        {**CUSTOMER, "meter_id": "visitors"},
        {"consumed_units": consumed, "credited_units": 100, "balance": 100 - consumed},
        within=within,
    )


SEATS: Reducer = {
    "id": "seats",
    "kind": "usage",
    "meters": [meter("seats")],
    "filter": {"conjunction": "and", "clauses": []},
    "aggregation": {"func": "last", "property": "seats"},
}


def seats_snapshot(
    last: float, last_at: int, *, events: int, cold_until: int = BUCKET
) -> Snapshot:
    return {
        **INITIAL,
        "reducer_id": "seats",
        "cold_until": cold_until,
        "version": cold_until + 1,
        "count": events,
        "last": last,
        "last_at": last_at,
    }


def set_seats(at: float, client: str, seats: float, *, timestamp: str) -> IngestStep:
    return IngestStep(
        at,
        client,
        {
            "events": [
                {
                    **CUSTOMER,
                    "name": "seats_changed",
                    "external_id": f"event-{next(_ids)}",
                    "timestamp": timestamp,
                    "metadata": {"seats": seats},
                }
            ]
        },
    )


def expect_seats(
    at: float, client: str, consumed: float, *, within: float = 2
) -> ReadStep:
    return ReadStep(
        at,
        client,
        {**CUSTOMER, "meter_id": "seats"},
        {"consumed_units": consumed, "credited_units": 100, "balance": 100 - consumed},
        within=within,
    )


# Polar's grants of the customer: `pro` to the whole team, a seat to `bob`.
GRANTS: GrantsSnapshot = {
    **CUSTOMER,
    "customer_id": None,
    "customer_exists": True,
    "version": BUCKET + 1,
    "benefits": [
        {
            "id": "pro",
            "external_id": "pro-plan",
            "member_id": None,
            "external_member_id": None,
        },
        {
            "id": "seat",
            "external_id": None,
            "member_id": "member-bob",
            "external_member_id": "bob",
        },
    ],
}


PRO: GrantedBenefit = {
    "id": "pro",
    "external_id": "pro-plan",
    "metadata": {"fees_percent": 5, "priority_support": True},
}


def benefit(
    at: float, client: str, expected: GrantedBenefit | None, selector: BenefitRequest
) -> BenefitStep:
    return BenefitStep(at, client, {**CUSTOMER, **selector}, expected, within=2)


SCENARIOS = [
    Scenario(
        "shared consumption and restart",
        CONFIGURATION,
        [INITIAL, CREDITS],
        [
            expect(0, "writer", 0),
            expect(0, "reader", 0),
            emit(0.2, "writer", 7),
            expect(0.3, "writer", 7, within=0),
            expect(0.3, "reader", 7),
            emit(0.5, "reader", 3),
            expect(0.6, "writer", 10),
            expect(0.6, "reader", 10, within=0),
            RestartStep(0.8, "reader"),
            expect(1.2, "reader", 10),
        ],
    ),
    Scenario(
        "concurrent writers",
        CONFIGURATION,
        [INITIAL, CREDITS],
        [
            *(expect(0, client, 0, within=0.4) for client in CONCURRENT_CLIENTS),
            *(
                step
                for round_index in range(5)
                for step in [
                    *(
                        emit(0.5 + round_index * 0.3, writer, units)
                        for units, writer in enumerate(WRITERS, start=1)
                    ),
                    *(
                        expect(
                            0.510 + round_index * 0.3,
                            client,
                            (round_index + 1) * 10,
                            within=0.2,
                        )
                        for client in CONCURRENT_CLIENTS
                    ),
                ]
            ),
            *(expect(2, client, 50, within=0) for client in CONCURRENT_CLIENTS),
        ],
    ),
    Scenario(
        "snapshot reconciliation",
        CONFIGURATION,
        [INITIAL, CREDITS],
        [
            expect(0, "writer", 0),
            expect(0, "reader", 0),
            seven := emit(0.2, "writer", 7),
            expect(0.3, "reader", 7),
            emit(0.4, "reader", 4, timestamp="2026-10-12T12:05:00Z"),
            ingested(0.45, seven),
            SnapshotStep(
                0.5,
                {
                    **INITIAL,
                    "cold_until": BUCKET + BUCKET_SIZE,
                    "version": BUCKET + BUCKET_SIZE + 1,
                    "count": 1,
                    "sum": 7,
                    "min": 7,
                    "max": 7,
                },
            ),
            expect(0.7, "writer", 11),
            expect(0.7, "reader", 11),
            # A late event in a cold bucket counts until Polar confirms it.
            emit(0.9, "writer", 7),
            expect(1, "writer", 18, within=0),
            expect(1, "reader", 18),
        ],
    ),
    Scenario(
        "server confirmation",
        CONFIGURATION,
        [INITIAL, CREDITS],
        [
            expect(0, "writer", 0),
            expect(0, "reader", 0),
            seven := emit(0.2, "writer", 7),
            expect(0.3, "reader", 7),
            # Polar stored the event: sealing the bucket settles it, counted once.
            ingested(0.4, seven),
            SnapshotStep(0.5, sealed(1, 1, 7)),
            expect(0.7, "writer", 7),
            expect(0.7, "reader", 7),
            # A late event Polar has not stored stays pending through a snapshot.
            late := emit(0.9, "writer", 7),
            expect(1, "writer", 14, within=0),
            SnapshotStep(1.1, sealed(2, 1, 7)),
            expect(1.3, "writer", 14),
            expect(1.3, "reader", 14),
            # Stored at last, it leaves pending as the snapshot counting it applies.
            ingested(1.4, late),
            SnapshotStep(1.5, sealed(3, 2, 14)),
            expect(1.7, "writer", 14),
            expect(1.7, "reader", 14),
        ],
    ),
    Scenario(
        "independent reducer snapshots and weighted average",
        {
            "reducers": [
                {**TOKENS, "meters": [meter("meter"), meter("shared")]},
                {
                    "id": "average",
                    "kind": "usage",
                    "meters": [meter("average-meter")],
                    "filter": {"conjunction": "and", "clauses": []},
                    "aggregation": {"func": "avg", "property": "tokens"},
                },
                credit_reducer("meter"),
                credit_reducer("shared"),
                credit_reducer("average-meter"),
            ]
        },
        [
            {**INITIAL, "count": 2, "sum": 20, "min": 5, "max": 15},
            {
                **INITIAL,
                "reducer_id": "average",
                "count": 2,
                "sum": 20,
                "min": 5,
                "max": 15,
            },
            CREDITS,
            credits(200, meter_id="shared"),
            credits(150, meter_id="average-meter"),
        ],
        [
            two := emit(0.2, "writer", 2),
            eight := emit(0.2, "reader", 8),
            expect(0.3, "reader", 30),
            ReadStep(
                0.3,
                "reader",
                {**CUSTOMER, "meter_id": "average-meter"},
                {"consumed_units": 7.5},
            ),
            emit(0.4, "writer", 4, timestamp="2026-10-12T12:05:00Z"),
            ingested(0.45, two, eight),
            SnapshotStep(
                0.5,
                {
                    **INITIAL,
                    "cold_until": BUCKET + BUCKET_SIZE,
                    "version": BUCKET + 2 * BUCKET_SIZE + 2,
                    "count": 4,
                    "sum": 30,
                    "min": 2,
                    "max": 15,
                },
            ),
            expect(0.7, "reader", 34),
            ReadStep(
                0.7,
                "reader",
                {**CUSTOMER, "meter_id": "shared"},
                {"consumed_units": 34, "credited_units": 200},
            ),
            ReadStep(
                0.7,
                "reader",
                {**CUSTOMER, "meter_id": "average-meter"},
                {"consumed_units": 6.8},
            ),
            SnapshotStep(
                0.8,
                {
                    **INITIAL,
                    "cold_until": BUCKET + BUCKET_SIZE,
                    "version": BUCKET + 2 * BUCKET_SIZE + 1,
                    "count": 4,
                    "sum": 999,
                },
            ),
            expect(0.9, "reader", 34),
            SnapshotStep(
                1,
                {
                    **INITIAL,
                    "cold_until": BUCKET + BUCKET_SIZE,
                    "version": BUCKET + 2 * BUCKET_SIZE + 3,
                    "count": 6,
                    "sum": 40,
                    "min": 2,
                    "max": 15,
                },
            ),
            expect(1.2, "reader", 44),
            ReadStep(
                1.2,
                "reader",
                {**CUSTOMER, "meter_id": "average-meter"},
                {"consumed_units": 6.8},
            ),
            RestartStep(1.3, "reader"),
            expect(1.6, "reader", 44),
        ],
        initial_reads=(
            expect(0, "writer", 20),
            expect(0, "reader", 20),
            ReadStep(
                0,
                "reader",
                {**CUSTOMER, "meter_id": "shared"},
                {"consumed_units": 20, "credited_units": 200, "balance": 180},
            ),
            ReadStep(
                0,
                "reader",
                {**CUSTOMER, "meter_id": "average-meter"},
                {"consumed_units": 10, "credited_units": 150, "balance": 140},
            ),
        ),
    ),
    Scenario(
        "cold read waits for the first snapshot",
        CONFIGURATION,
        [{**INITIAL, "count": 1, "sum": 5, "min": 5, "max": 5}, CREDITS],
        [expect(0, "reader", 5, within=0)],
    ),
    Scenario(
        "unknown customer reads none",
        CONFIGURATION,
        [INITIAL, CREDITS],
        [
            ReadStep(
                0,
                "reader",
                {"external_customer_id": "bob", "meter_id": "meter"},
                None,
            )
        ],
    ),
    Scenario(
        "reconnect after Polar drops the connection",
        CONFIGURATION,
        [INITIAL, CREDITS],
        [
            expect(0, "writer", 0),
            expect(0, "reader", 0),
            seven := emit(0.2, "writer", 7),
            DisconnectStep(0.4),
            three := emit(0.5, "reader", 3),
            expect(0.6, "writer", 10),
            ingested(1.4, seven, three),
            SnapshotStep(
                1.5,
                {
                    **INITIAL,
                    "cold_until": BUCKET + BUCKET_SIZE,
                    "version": BUCKET + BUCKET_SIZE + 1,
                    "count": 3,
                    "sum": 12,
                    "min": 2,
                    "max": 7,
                },
            ),
            expect(1.6, "writer", 12),
            expect(1.6, "reader", 12),
        ],
    ),
    Scenario(
        "redis outage fails fast then recovers",
        CONFIGURATION,
        [INITIAL, CREDITS],
        [
            expect(0, "writer", 0),
            expect(0, "reader", 0),
            emit(0.2, "writer", 5),
            expect(0.3, "reader", 5),
            RedisStep(0.5, available=False),
            ReadStep(
                0.7,
                "reader",
                {"external_customer_id": "bob", "meter_id": "meter"},
                None,
                failure=Failure("Redis is unavailable", within=0.5),
            ),
            IngestStep(
                0.7,
                "writer",
                {
                    "events": [
                        {
                            **CUSTOMER,
                            "name": "call",
                            "external_id": "redis-outage",
                            "metadata": {"tokens": 1},
                        }
                    ]
                },
                failure=Failure("Redis is unavailable", within=0.5),
            ),
            RedisStep(1, available=True),
            expect(1.2, "reader", 5, within=3),
            expect(1.2, "writer", 5, within=3),
        ],
    ),
    Scenario(
        "credit snapshot alone updates every client",
        CONFIGURATION,
        [INITIAL, CREDITS],
        [
            expect(0, "writer", 0),
            expect(0, "reader-1", 0),
            expect(0, "reader-2", 0),
            emit(0.2, "writer", 7),
            expect(0.3, "reader-1", 7),
            expect(0.3, "reader-2", 7),
            SnapshotStep(0.5, credits(150, version=BUCKET + 2)),
            expect(0.6, "writer", 7, credited=150),
            expect(0.6, "reader-1", 7, credited=150),
            expect(0.6, "reader-2", 7, credited=150),
        ],
    ),
    Scenario(
        "stale credit snapshot is ignored",
        CONFIGURATION,
        [INITIAL, CREDITS],
        [
            expect(0, "writer", 0),
            expect(0, "reader", 0),
            SnapshotStep(0.2, credits(150, version=BUCKET + 3)),
            expect(0.3, "writer", 0, credited=150),
            expect(0.3, "reader", 0, credited=150),
            SnapshotStep(0.5, credits(999, version=BUCKET + 2)),
            expect(0.8, "writer", 0, credited=150, within=0),
            expect(0.8, "reader", 0, credited=150, within=0),
        ],
    ),
    Scenario(
        "unique meter",
        {"reducers": [VISITORS, credit_reducer("visitors")]},
        [visitors_snapshot("ann", "bob", events=3), credits(100, meter_id="visitors")],
        [
            expect_visitors(0, "writer", 2),
            expect_visitors(0, "reader", 2),
            # Polar already counted bob: a repeat adds nothing, a new visitor adds one.
            bob := visit(0.2, "writer", "bob"),
            carl := visit(0.3, "reader", "carl"),
            expect_visitors(0.4, "writer", 3),
            expect_visitors(0.4, "reader", 3),
            again := visit(0.5, "writer", "carl"),
            expect_visitors(0.6, "reader", 3),
            # Polar stored the visits: sealing their bucket settles them, counted once.
            ingested(0.7, bob, carl, again),
            SnapshotStep(
                0.8,
                visitors_snapshot(
                    "ann",
                    "bob",
                    "carl",
                    events=6,
                    cold_until=BUCKET + 2 * BUCKET_SIZE,
                    version=BUCKET + 2 * BUCKET_SIZE + 1,
                ),
            ),
            expect_visitors(1, "writer", 3),
            expect_visitors(1, "reader", 3),
            # A late visit into a cold bucket counts until Polar confirms it.
            visit(1.2, "reader", "dan"),
            expect_visitors(1.3, "reader", 4, within=0),
            expect_visitors(1.3, "writer", 4),
        ],
    ),
    Scenario(
        "last meter",
        {"reducers": [SEATS, credit_reducer("seats")]},
        [seats_snapshot(10, BUCKET - 1, events=1), credits(100, meter_id="seats")],
        [
            expect_seats(0, "writer", 10),
            expect_seats(0, "reader", 10),
            newer := set_seats(
                0.2, "writer", 4.5, timestamp="2026-10-12T12:05:00.000002Z"
            ),
            # Older than the event the other client tracked: it changes nothing.
            older := set_seats(
                0.4, "reader", 8, timestamp="2026-10-12T12:05:00.000001Z"
            ),
            expect_seats(0.5, "writer", 4.5),
            expect_seats(0.5, "reader", 4.5),
            # On a tie, the greatest value counts, whichever client tracked it.
            greater := set_seats(
                0.6, "reader", 6, timestamp="2026-10-12T12:05:00.000002Z"
            ),
            lower := set_seats(
                0.7, "writer", 5, timestamp="2026-10-12T12:05:00.000002Z"
            ),
            expect_seats(0.8, "writer", 6),
            expect_seats(0.8, "reader", 6),
            ingested(0.9, newer, older, greater, lower),
            SnapshotStep(
                1,
                seats_snapshot(
                    6,
                    BUCKET + BUCKET_SIZE + 2,
                    events=5,
                    cold_until=BUCKET + 2 * BUCKET_SIZE,
                ),
            ),
            expect_seats(1.2, "writer", 6),
            expect_seats(1.2, "reader", 6),
        ],
    ),
    Scenario(
        "fractional usage",
        CONFIGURATION,
        [INITIAL, credits(2000)],
        [
            expect(0, "writer", 0, credited=2000),
            expect(0, "reader", 0, credited=2000),
            *(
                emit(0.2 + index * 0.05, ("writer", "reader")[index % 2], units)
                for index, units in enumerate(FRACTIONAL_USAGE)
            ),
            expect(0.5, "writer", sum(FRACTIONAL_USAGE), credited=2000),
            expect(0.5, "reader", sum(FRACTIONAL_USAGE), credited=2000),
            RestartStep(0.8, "reader"),
            expect(1.2, "reader", sum(FRACTIONAL_USAGE), credited=2000),
        ],
    ),
    Scenario(
        "benefit checks",
        {**CONFIGURATION, "benefits": [PRO]},
        [INITIAL],
        [
            benefit(0, "writer", PRO, {"benefit_id": "pro"}),
            benefit(
                0,
                "reader",
                PRO,
                {"external_benefit_id": "pro-plan", "external_member_id": "carol"},
            ),
            # A benefit the configuration does not hold: no metadata.
            benefit(
                0,
                "writer",
                {"id": "seat", "external_id": None, "metadata": {}},
                {"benefit_id": "seat", "external_member_id": "bob"},
            ),
            benefit(
                0,
                "reader",
                None,
                {"benefit_id": "seat", "external_member_id": "carol"},
            ),
            BenefitStep(
                0,
                "writer",
                {"external_customer_id": "mallory", "benefit_id": "pro"},
                None,
                within=2,
            ),
            GrantsStep(
                0.5,
                {**GRANTS, "version": BUCKET + 2, "benefits": GRANTS["benefits"][1:]},
            ),
            benefit(0.6, "writer", None, {"benefit_id": "pro"}),
            benefit(0.6, "reader", None, {"benefit_id": "pro"}),
        ],
        grants=[GRANTS],
    ),
]
