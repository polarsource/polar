import base64
import collections.abc
import contextlib
import copy
import datetime
import functools
import itertools
import json
import pathlib
import time
import types
import typing
import urllib.parse
import uuid
from unittest.mock import DEFAULT, AsyncMock

import anyio
import anyio.lowlevel
import httpx2
import pytest
from fakeredis import FakeAsyncRedis, FakeAsyncRedisConnection, FakeServer
from opentelemetry.sdk.metrics.export import (
    ExponentialHistogramDataPoint,
    MetricExporter,
    MetricExportResult,
    MetricsData,
)
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    SimpleSpanProcessor,
    SpanExporter,
    SpanExportResult,
)
from redis.asyncio import BlockingConnectionPool, Redis
from redis.exceptions import AuthenticationError, AuthorizationError, ResponseError
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import TimeoutError as RedisTimeoutError

from polar import __version__
from polar._redis import REDIS_CONNECTIONS, RedisReconnectBackoff
from polar.auth import AsyncExchange, WorkloadIdentity
from polar.base import deserialize
from polar.benefit import GrantedBenefit
from polar.metering.errors import UnknownMeterError
from polar.metering.events import EventInput
from polar.metering.queue.redis import RedisEventQueue
from polar.outpost import NotReadyError
from polar.outpost.client import (
    APPLY_GRANTS_SCRIPT,
    APPLY_SNAPSHOT_SCRIPT,
    CONFIRM_SCRIPT,
    READ_GRANTS_SCRIPT,
    READ_STATES_SCRIPT,
    WRITE_BUCKET_SCRIPT,
    Outpost,
    Snapshot,
    _is_transient_error,
    grants_snapshots,
    is_sampled,
)
from polar.outpost.errors import (
    PolarOutpostError,
    UnavailableRedisError,
)
from polar.outpost.reducer import (
    BUCKET_SIZE,
    EPOCH,
    get_bucket_start,
    hash_unique_value,
)
from polar.outpost.state import _number, consumed_units, decode_state
from polar.outpost.telemetry import SAMPLE_RATE_ATTRIBUTE, TELEMETRY_ENV
from polar.v2026_04 import PolarAsync
from polar.v2027_01.webhooks import WebhookPayload
from tests.redis import READ_ONLY_ERRORS, _cost, _fake_redis_pool, fail_over

_ids = itertools.count(1)
TIMESTAMP = "2026-10-12T12:00:00Z"
BUCKET = get_bucket_start(datetime.datetime.fromisoformat(TIMESTAMP))


def _meter(
    id: str, external_id: str | None = None, is_current: bool = True
) -> dict[str, typing.Any]:
    return {"id": id, "external_id": external_id, "is_current": is_current}


CONFIGURATION: dict[str, typing.Any] = {
    "organization_id": "org-1",
    "reducers": [
        {
            "id": "tokens",
            "kind": "usage",
            "meters": [_meter("meter")],
            "filter": {"conjunction": "and", "clauses": []},
            "aggregation": {"func": "sum", "property": "tokens"},
        },
        {
            "id": "credits",
            "kind": "credit",
            "meters": [_meter("meter")],
            "filter": {
                "conjunction": "and",
                "clauses": [
                    {"property": "source", "operator": "eq", "value": "system"},
                    {"property": "name", "operator": "eq", "value": "meter.credited"},
                    {"property": "meter_id", "operator": "eq", "value": "meter"},
                ],
            },
            "aggregation": {"func": "sum", "property": "units"},
        },
    ],
}


@pytest.fixture(autouse=True)
def short_snapshot_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    defaults = Outpost.__init__.__kwdefaults__
    assert defaults is not None
    monkeypatch.setitem(defaults, "snapshot_timeout", 0.1)


@pytest.fixture(autouse=True)
def exported_spans(monkeypatch: pytest.MonkeyPatch) -> list[ReadableSpan]:
    exported: list[ReadableSpan] = []

    class Exporter(SpanExporter):
        def export(
            self, spans: collections.abc.Sequence[ReadableSpan]
        ) -> SpanExportResult:
            exported.extend(spans)
            return SpanExportResult.SUCCESS

    monkeypatch.delenv(TELEMETRY_ENV, raising=False)
    monkeypatch.setattr(
        "polar.outpost.telemetry.BufferSpanExporter", lambda *_: Exporter()
    )
    monkeypatch.setattr(
        "polar.outpost.telemetry.BatchSpanProcessor", SimpleSpanProcessor
    )
    return exported


@pytest.fixture(autouse=True)
def exported_metrics(monkeypatch: pytest.MonkeyPatch) -> list[MetricsData]:
    exported: list[MetricsData] = []

    class Exporter(MetricExporter):
        def export(
            self,
            metrics_data: MetricsData,
            timeout_millis: float = 10_000,
            **kwargs: typing.Any,
        ) -> MetricExportResult:
            exported.append(metrics_data)
            return MetricExportResult.SUCCESS

        def force_flush(self, timeout_millis: float = 10_000) -> bool:
            return True

        def shutdown(
            self, timeout_millis: float = 30_000, **kwargs: typing.Any
        ) -> None:
            pass

    monkeypatch.setattr(
        "polar.outpost.telemetry.BufferMetricExporter", lambda *_: Exporter()
    )
    return exported


def _data_points(exported: list[MetricsData], name: str) -> list[typing.Any]:
    return [
        point
        for metrics_data in exported
        for resource_metrics in metrics_data.resource_metrics
        for scope_metrics in resource_metrics.scope_metrics
        for metric in scope_metrics.metrics
        if metric.name == name
        for point in metric.data.data_points
    ]


async def _credit(
    redis: Redis, units: int, customer: str = "external:alice", reducer: str = "credits"
) -> None:
    await redis.hset(
        f"outpost:v1:org-1:state:{customer}:{reducer}",
        mapping={"cold_until": BUCKET, "cold:sum": units},
    )


@pytest.fixture
def without_telemetry(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(TELEMETRY_ENV, "0")


@pytest.fixture
def configuration() -> dict[str, typing.Any]:
    return copy.deepcopy(CONFIGURATION)


@pytest.fixture
def snapshots() -> dict[str, dict[str, typing.Any]]:
    return {}


# Every request Outpost sent Polar: its route, and its body, or its cursor for a pull.
@pytest.fixture
def polar_requests() -> list[tuple[str, typing.Any]]:
    return []


def _requested(
    polar_requests: list[tuple[str, typing.Any]], route: str
) -> list[typing.Any]:
    return [body for requested, body in polar_requests if requested == route]


def _pulls(polar_requests: list[tuple[str, typing.Any]]) -> int:
    return len(_requested(polar_requests, "GET /v1/outpost/changes"))


# Outpost's wall clock, which a test moves forward by its elapsed seconds.
@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> types.SimpleNamespace:
    clock = types.SimpleNamespace(elapsed=0.0)
    patched_time = types.SimpleNamespace(
        perf_counter=time.perf_counter,
        time_ns=time.time_ns,
        time=lambda: time.time() + clock.elapsed,
    )
    monkeypatch.setattr("polar.outpost.client.time", patched_time)
    monkeypatch.setattr("polar.metering.queue.redis.time", patched_time)
    monkeypatch.setattr("polar._redis.time", patched_time)
    return clock


# Polar's change log: the next pull of any instance takes them.
@pytest.fixture
def changes() -> dict[str, typing.Any]:
    return {
        "changes": [],
        "grants": [],
        "reset": False,
        "configuration_changed": False,
        "cursor": 0,
        "status": 200,
        "delay": 0,
    }


# The benefits Polar grants every customer asked for; None for a customer it does not know.
@pytest.fixture
def benefit_grants() -> dict[str, typing.Any]:
    return {"benefits": None}


# Polar's answer to a configuration request, and how long it holds it back in seconds.
@pytest.fixture
def configuration_status() -> dict[str, float]:
    return {"status": 200, "delay": 0}


# Polar's answer to every request when set: 401 refuses Outpost.
@pytest.fixture
def refusal() -> dict[str, int | None]:
    return {"status": None}


# The events Polar counted: a confirm request is answered with the ids among them and the
# snapshot read with them, the requested customer's unless overridden.
@pytest.fixture
def ingested() -> set[str]:
    return set()


@pytest.fixture
def confirmations() -> dict[str, typing.Any]:
    return {"answer": True, "snapshot": None, "on_confirm": None}


# The telemetry relays Polar received: their path and body.
@pytest.fixture
def telemetry_requests() -> list[tuple[str, bytes]]:
    return []


# Polar's answer to a telemetry relay, and how long it holds it back in seconds.
@pytest.fixture
def telemetry_status() -> dict[str, float]:
    return {"status": 200, "delay": 0}


# Polar's answer to a meter usage request, the size of each request, and the most
# requests it held at once.
@pytest.fixture
def meter_usage() -> dict[str, typing.Any]:
    return {
        "status": 200,
        "failures": 0,
        "batches": [],
        "in_flight": 0,
        "most_in_flight": 0,
    }


# Each ingest request's events, the statuses Polar answers the next ones with, and how long
# it holds each answer back in seconds.
@pytest.fixture
def ingest() -> dict[str, typing.Any]:
    return {"requests": [], "statuses": [], "delay": 0, "refused": set()}


# Polar's side of Outpost: the configuration, the snapshots, the confirmations and the changes.
# A snapshot's "delay" holds its answer back, in seconds.
@pytest.fixture
async def polar_client(
    configuration: dict[str, typing.Any],
    snapshots: dict[str, dict[str, typing.Any]],
    polar_requests: list[tuple[str, typing.Any]],
    changes: dict[str, typing.Any],
    refusal: dict[str, int | None],
    ingested: set[str],
    confirmations: dict[str, typing.Any],
    configuration_status: dict[str, float],
    meter_usage: dict[str, typing.Any],
    telemetry_requests: list[tuple[str, bytes]],
    telemetry_status: dict[str, float],
    ingest: dict[str, typing.Any],
    benefit_grants: dict[str, typing.Any],
) -> collections.abc.AsyncIterator[httpx2.AsyncClient]:
    def identity(body: dict[str, typing.Any]) -> str:
        kind = "customer" if "customer_id" in body else "external"
        identifier = body.get("customer_id", body.get("external_customer_id"))
        return f"{kind}:{identifier}:{body['reducer_id']}"

    async def app(scope: typing.Any, receive: typing.Any, send: typing.Any) -> None:
        # Each organization's token: organizations can share a Redis.
        token = dict(scope["headers"])[b"authorization"]
        assert token in (
            b"Bearer test-token",
            b"Bearer other-token",
            b"Bearer org-2-token",
        )
        data = b""
        while True:
            message = await receive()
            data += message.get("body", b"")
            if not message.get("more_body"):
                break
        json_body = b"json" in dict(scope["headers"]).get(b"content-type", b"")
        body: typing.Any = json.loads(data) if data and json_body else None

        async def respond(
            answer: typing.Any,
            status: int = 200,
            headers: tuple[tuple[bytes, bytes], ...] = (),
        ) -> None:
            await send(
                {
                    "type": "http.response.start",
                    "status": status,
                    "headers": [(b"content-type", b"application/json"), *headers],
                }
            )
            await send(
                {"type": "http.response.body", "body": json.dumps(answer).encode()}
            )

        if refusal["status"] is not None:
            return await respond({}, refusal["status"])
        route = f"{scope['method']} {scope['path']}"
        if route == "GET /v1/outpost/configuration":
            polar_requests.append((route, None))
            if configuration_status["status"] != 200:
                return await respond({}, int(configuration_status["status"]))
            answer = copy.deepcopy(configuration)
            if token == b"Bearer org-2-token":
                answer["organization_id"] = "org-2"
            await anyio.sleep(configuration_status["delay"])
            return await respond(answer)
        if route in (
            "POST /v1/outpost/telemetry",
            "POST /v1/outpost/telemetry/metrics",
        ):
            telemetry_requests.append((scope["path"], data))
            await anyio.sleep(telemetry_status["delay"])
            return await respond({}, int(telemetry_status["status"]))
        if route == "POST /v1/outpost/meter-usage":
            meter_usage["batches"].append(len(body["identities"]))
            answers = []
            delay = 0
            for requested in body["identities"]:
                polar_requests.append((route, requested))
                snapshot = snapshots.get(identity(requested))
                if snapshot is None:
                    continue
                snapshot = dict(snapshot)
                delay = max(delay, snapshot.pop("delay", 0))
                answers.append(
                    {
                        "customer_exists": True,
                        **snapshot,
                        "reducer_id": requested["reducer_id"],
                    }
                )
            if meter_usage["status"] != 200:
                return await respond({}, meter_usage["status"])
            if meter_usage["failures"]:
                meter_usage["failures"] -= 1
                # A proxy's wait is not Polar's: only a rate limit sets the pace.
                return await respond({}, 503, ((b"retry-after", b"30"),))
            meter_usage["in_flight"] += 1
            meter_usage["most_in_flight"] = max(
                meter_usage["most_in_flight"], meter_usage["in_flight"]
            )
            await anyio.sleep(delay)
            meter_usage["in_flight"] -= 1
            return await respond(answers)
        if route == "POST /v1/outpost/benefit-grants":
            polar_requests.append((route, body["identities"]))
            benefits = benefit_grants["benefits"]
            return await respond(
                [
                    {
                        "customer_id": None,
                        "external_customer_id": None,
                        **requested,
                        "customer_exists": benefits is not None,
                        "version": 1,
                        "benefits": benefits or [],
                    }
                    for requested in body["identities"]
                ]
            )
        if route == "POST /v1/outpost/confirm":
            polar_requests.append((route, body))
            # Unanswered: the client gives up after its confirm timeout.
            if not confirmations["answer"]:
                await anyio.sleep_forever()
            on_confirm = confirmations["on_confirm"]
            if on_confirm is not None:
                await on_confirm(body)
            answered = dict(confirmations["snapshot"] or snapshots[identity(body)])
            answered.pop("delay", None)
            if "buckets" in body:
                return await respond(
                    {
                        "reducer_id": body["reducer_id"],
                        "customer_id": body.get("customer_id"),
                        "external_customer_id": body.get("external_customer_id"),
                        "buckets": [
                            {
                                "bucket_start": bucket["bucket_start"],
                                "ids": [
                                    external_id
                                    for external_id in bucket["ids"]
                                    if external_id in ingested
                                ],
                            }
                            for bucket in body["buckets"]
                        ],
                        "snapshot": {
                            "customer_exists": True,
                            **answered,
                            "reducer_id": body["reducer_id"],
                        },
                    }
                )
            return await respond(
                {
                    "reducer_id": body["reducer_id"],
                    "customer_id": body.get("customer_id"),
                    "external_customer_id": body.get("external_customer_id"),
                    "bucket_start": body["bucket_start"],
                    "ids": [
                        external_id
                        for external_id in body["ids"]
                        if external_id in ingested
                    ],
                    "snapshot": {
                        "customer_exists": True,
                        **answered,
                        "reducer_id": body["reducer_id"],
                    },
                }
            )
        if route == "POST /v1/events/ingest":
            ingest["requests"].append(body["events"])
            # Polar's validation names each event it refuses by its index.
            refused = [
                {
                    "type": "value_error",
                    "loc": ["body", "events", index, "timestamp"],
                    "msg": "Refused",
                }
                for index, event in enumerate(body["events"])
                if event["external_id"] in ingest["refused"]
            ]
            if refused:
                return await respond(
                    {"error": "RequestValidationError", "detail": refused}, 422
                )
            status = ingest["statuses"].pop(0) if ingest["statuses"] else 200
            await anyio.sleep(ingest["delay"])
            return await respond(
                {"inserted": len(body["events"]), "duplicates": 0},
                status,
                ((b"retry-after", b"30"),) if status == 429 else (),
            )
        if route == "GET /v1/outpost/changes":
            query = urllib.parse.parse_qs(scope["query_string"].decode())
            polar_requests.append((route, query.get("cursor", [None])[0]))
            if changes["status"] != 200:
                return await respond({}, changes["status"])
            changes["cursor"] += 1
            page = {
                "changes": [
                    {"customer_exists": True, **change} for change in changes["changes"]
                ],
                "grants": changes["grants"],
                "cursor": f"{changes['cursor']}-0",
                "has_more": False,
                "reset": changes["reset"],
                "configuration_changed": changes["configuration_changed"],
                "next_poll_in": 30,
            }
            changes.update(
                changes=[], grants=[], reset=False, configuration_changed=False
            )
            await anyio.sleep(changes["delay"])
            return await respond(page)
        await respond({}, 404)

    async with httpx2.AsyncClient(
        base_url="http://polar.test",
        headers={"Authorization": "Bearer test-token"},
        transport=httpx2.ASGITransport(app),
    ) as client:
        yield client


async def _deliver(
    outpost: Outpost, changes: dict[str, typing.Any], *snapshots: dict[str, typing.Any]
) -> None:
    """Adds snapshots to Polar's changes and pulls them."""
    changes["changes"].extend(snapshots)
    await outpost._pull()


@pytest.mark.anyio
async def test_ingest_accepts_single_events(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
) -> None:
    url, redis = redis_connection
    events: list[EventInput] = [
        {
            "name": "call",
            "external_customer_id": "alice",
            "timestamp": TIMESTAMP,
            "external_id": "event-1",
            "metadata": {"tokens": 3},
        },
        {
            "name": "call",
            "external_id": f"event-{next(_ids)}",
            "customer_id": "alice",
            "metadata": {"tokens": 5},
        },
    ]
    async with Outpost(url, client=polar_client) as outpost:
        for event in events:
            await outpost.track(event)
    field = f"bucket:{BUCKET}:sum"
    assert (
        await redis.hget("outpost:v1:org-1:state:external:alice:tokens", field) == b"3"
    )
    own = await redis.hgetall("outpost:v1:org-1:state:customer:alice:tokens")
    assert any(
        isinstance(field, bytes)
        and field.startswith(b"bucket:")
        and field.endswith(b":sum")
        and value == b"5"
        for field, value in own.items()
    )


@pytest.mark.anyio
async def test_ingest_requires_external_id(
    redis_connection: tuple[str, Redis], polar_client: httpx2.AsyncClient
) -> None:
    url, _ = redis_connection
    async with Outpost(url, client=polar_client) as outpost:
        with pytest.raises(ValueError, match="external_id"):
            await outpost.track({"name": "call", "external_customer_id": "alice"})


@pytest.mark.anyio
@pytest.mark.parametrize(("bucket_count", "fail"), [(0, False), (3, False), (3, True)])
async def test_ingest_pipelines_buckets(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    configuration: dict[str, typing.Any],
    monkeypatch: pytest.MonkeyPatch,
    bucket_count: int,
    fail: bool,
) -> None:
    url, redis = redis_connection
    reducer, credit = configuration["reducers"]
    configuration["reducers"] = [
        {**reducer, "id": f"tokens-{i}", "meters": [_meter(f"meter-{i}")]}
        for i in range(bucket_count)
    ] + [
        {**credit, "id": f"credits-{i}", "meters": [_meter(f"meter-{i}")]}
        for i in range(bucket_count)
    ]
    for i in range(bucket_count):
        await redis.hset(
            f"outpost:v1:org-1:state:external:alice:tokens-{i}", "cold_until", BUCKET
        )
        await _credit(redis, 100, reducer=f"credits-{i}")
    async with Outpost(url, client=polar_client) as outpost:
        assert outpost._redis is not None
        pipeline = outpost._redis.pipeline(transaction=False)
        execute = AsyncMock(wraps=pipeline.execute)
        monkeypatch.setattr(pipeline, "execute", execute)
        monkeypatch.setattr(outpost._redis, "pipeline", lambda **kwargs: pipeline)
        await outpost.track(
            {
                "name": "call",
                "external_id": f"event-{next(_ids)}",
                "external_customer_id": "alice",
                "timestamp": TIMESTAMP,
                "metadata": {"tokens": 3},
            }
        )
        assert execute.await_count == bool(bucket_count)
        for i in range(bucket_count):
            meter = await outpost.meter(
                meter_id=f"meter-{i}", external_customer_id="alice"
            )
            assert meter is not None
            assert meter.consumed_units == 3
            assert meter.balance == 97
            assert (
                await redis.hget(
                    f"outpost:v1:org-1:state:external:alice:tokens-{i}",
                    f"bucket:{BUCKET}:count",
                )
                == b"1"
            )
        if fail:
            await redis.hset(
                "outpost:v1:org-1:state:external:alice:tokens-1",
                f"bucket:{BUCKET}:sum",
                "invalid",
            )
            execute.reset_mock()
            with pytest.raises(ResponseError):
                await outpost.track(
                    {
                        "name": "call",
                        "external_id": f"event-{next(_ids)}",
                        "external_customer_id": "alice",
                        "timestamp": TIMESTAMP,
                        "metadata": {"tokens": 2},
                    }
                )
            execute.assert_awaited_once()
            for i in (0, 2):
                meter = await outpost.meter(
                    meter_id=f"meter-{i}", external_customer_id="alice"
                )
                assert meter is not None
                assert meter.consumed_units == 5
                assert meter.balance == 95
                assert (
                    await redis.hget(
                        f"outpost:v1:org-1:state:external:alice:tokens-{i}",
                        f"bucket:{BUCKET}:sum",
                    )
                    == b"5"
                )


@pytest.mark.anyio
@pytest.mark.parametrize("flush_scripts", [False, True])
async def test_ingest_writes_a_single_bucket_without_a_pipeline(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    flush_scripts: bool,
) -> None:
    url, redis = redis_connection
    await redis.hset(
        "outpost:v1:org-1:state:external:alice:tokens", "cold_until", BUCKET
    )
    await _credit(redis, 100)
    async with Outpost(url, client=polar_client) as outpost:
        assert outpost._redis is not None
        # Redis no longer has the script cached: the write falls back to EVAL.
        if flush_scripts:
            await redis.script_flush()
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(
                outpost._redis,
                "pipeline",
                lambda **kwargs: pytest.fail("one bucket needs no pipeline"),
            )
            await outpost.track(
                {
                    "name": "call",
                    "external_id": f"event-{next(_ids)}",
                    "external_customer_id": "alice",
                    "timestamp": TIMESTAMP,
                    "metadata": {"tokens": 3},
                }
            )
        meter = await outpost.meter(meter_id="meter", external_customer_id="alice")
        assert meter is not None
        assert meter.consumed_units == 3
        assert meter.balance == 97
        assert (
            await redis.hget(
                "outpost:v1:org-1:state:external:alice:tokens", f"bucket:{BUCKET}:count"
            )
            == b"1"
        )


@pytest.mark.anyio
async def test_keeps_an_instance_id_while_started(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
) -> None:
    url, _ = redis_connection
    outpost = Outpost(url, client=polar_client)
    async with outpost:
        await outpost.track(
            {"name": "call", "external_customer_id": "alice", "external_id": "event"}
        )
        assert outpost.connection_id is not None
        uuid.UUID(outpost.connection_id)
    assert outpost.connection_id is None


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("func", "expected"),
    [("count", 4), ("sum", 4), ("min", -2), ("max", 4), ("avg", 1)],
)
async def test_customer_meter_reads_at_once_on_the_writer_and_its_peers(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    func: str,
    expected: int,
    polar_requests: list[tuple[str, typing.Any]],
    configuration: dict[str, typing.Any],
) -> None:
    url, redis = redis_connection
    configuration["reducers"][0]["aggregation"]["func"] = func
    await redis.hset(
        "outpost:v1:org-1:state:external:alice:tokens",
        mapping={
            "cold_until": BUCKET,
            "cold:count": 2,
            "cold:sum": 2,
            "cold:min": 2,
            "cold:max": 2,
            f"bucket:{BUCKET - BUCKET_SIZE}:sum": 999,
        },
    )
    await _credit(redis, 20)
    async with (
        Outpost(url, client=polar_client) as writer,
        Outpost(url, client=polar_client) as reader,
    ):
        await reader.actor(external_customer_id="alice")
        for value in (-2, 4):
            await writer.track(
                {
                    "name": "call",
                    "external_id": f"event-{next(_ids)}",
                    "external_customer_id": "alice",
                    "timestamp": TIMESTAMP,
                    "metadata": {"tokens": value},
                }
            )
        own_meter = await writer.meter(external_customer_id="alice", meter_id="meter")
        assert own_meter is not None and own_meter.consumed_units == expected
        meter = await reader.meter(external_customer_id="alice", meter_id="meter")
    assert meter is not None
    assert meter.consumed_units == expected
    assert meter.credited_units == 20
    assert meter.balance == 20 - expected
    assert len(_requested(polar_requests, "GET /v1/outpost/configuration")) == 1
    assert not polar_client.is_closed


@pytest.mark.anyio
async def test_talks_to_redis_over_one_connection(
    redis_connection: tuple[str, Redis], polar_client: httpx2.AsyncClient
) -> None:
    url, redis = redis_connection
    before = len(await redis.client_list())
    async with Outpost(url, client=polar_client):
        assert len(await redis.client_list()) == before + 1


@pytest.mark.usefixtures("without_telemetry")
@pytest.mark.anyio
async def test_waits_for_a_redis_connection_once_its_pool_is_full(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url, _ = redis_connection
    read_response = FakeAsyncRedisConnection.read_response

    # Each answer takes a moment: the commands overlap, as on a cold start.
    async def slow(
        connection: FakeAsyncRedisConnection, **kwargs: typing.Any
    ) -> typing.Any:
        await anyio.sleep(0.01)
        return await read_response(connection, **kwargs)

    monkeypatch.setattr(FakeAsyncRedisConnection, "read_response", slow)
    async with Outpost(url, client=polar_client) as outpost:
        redis = outpost._require_redis()

        async def ping() -> None:
            await redis.ping()

        async with anyio.create_task_group() as group:
            for _ in range(150):
                group.start_soon(ping)
        pool = redis.connection_pool
        opened = len(pool._available_connections) + len(pool._in_use_connections)
        assert opened <= REDIS_CONNECTIONS


@pytest.mark.anyio
async def test_reads_another_instances_write_at_once(
    redis_connection: tuple[str, Redis], polar_client: httpx2.AsyncClient
) -> None:
    url, redis = redis_connection
    await redis.hset(
        "outpost:v1:org-1:state:external:alice:tokens",
        mapping={"cold_until": BUCKET, "cold:sum": 10},
    )
    await _credit(redis, 100)
    async with (
        Outpost(url, client=polar_client) as writer,
        Outpost(url, client=polar_client) as reader,
    ):
        assert await _consumed(reader) == 10
        await writer.track(_usage(f"event-{next(_ids)}", 5))
        assert await _consumed(reader) == 15


@pytest.mark.anyio
async def test_bucket_ownership_and_internal_customer(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
) -> None:
    url, redis = redis_connection
    await redis.hset(
        "outpost:v1:org-1:state:customer:alice:tokens",
        mapping={
            "cold_until": BUCKET,
            "cold:sum": 10,
        },
    )
    await _credit(redis, 100, customer="customer:alice")
    async with Outpost(url, client=polar_client) as outpost:
        events: list[EventInput] = [
            {
                "name": "call",
                "external_id": f"event-{next(_ids)}",
                "customer_id": "alice",
                "timestamp": "2026-10-12T11:59:59Z",
                "metadata": {"tokens": 999},
            },
            {
                "name": "call",
                "external_id": f"event-{next(_ids)}",
                "customer_id": "alice",
                "timestamp": TIMESTAMP,
                "metadata": {"tokens": 2},
            },
        ]
        for event in events:
            await outpost.track(event)
        meter = await outpost.meter(customer_id="alice", meter_id="meter")
    assert meter is not None
    assert meter.customer_id == "alice"
    # The late event counts as pending until Polar confirms it.
    assert meter.consumed_units == 12 + 999
    assert (
        await redis.hget(
            "outpost:v1:org-1:state:customer:alice:tokens",
            f"bucket:{BUCKET - BUCKET_SIZE}:sum",
        )
        == b"999"
    )


@pytest.mark.anyio
async def test_reports_a_missing_snapshot_and_an_unknown_meter(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
) -> None:
    url, _ = redis_connection
    async with Outpost(url, client=polar_client) as outpost:
        await outpost.actor(external_customer_id="alice")
        await outpost.actor(external_customer_id="alice")
        with pytest.raises(UnknownMeterError):
            await outpost.meter(external_customer_id="alice", meter_id="unknown")
        with pytest.raises(NotReadyError, match="snapshot is not ready"):
            await outpost.meter(external_customer_id="alice", meter_id="meter")


@pytest.mark.anyio
async def test_reduces_a_meter_polar_aggregates_by_unique_values(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    configuration: dict[str, typing.Any],
    snapshots: dict[str, dict[str, typing.Any]],
) -> None:
    url, _ = redis_connection
    configuration["reducers"].append(
        {
            **configuration["reducers"][0],
            "id": "visitors",
            "meters": [_meter("visitors")],
            "aggregation": {"func": "unique", "property": "visitor"},
        }
    )
    # Polar already counted alice and bob.
    hashes = [hash_unique_value("alice"), hash_unique_value("bob")]
    assert hashes[0] is not None and hashes[1] is not None
    snapshots["external:alice:visitors"] = {
        **ALICE_SNAPSHOT,
        "count": 2,
        "sum": 0,
        "min": None,
        "max": None,
        "unique_hashes": base64.b64encode(hashes[0] + hashes[1]).decode(),
    }
    async with Outpost(url, client=polar_client) as outpost:
        for visitor in ("bob", "carol", "carol"):
            await outpost.track(
                {
                    "name": "visit",
                    "external_id": f"event-{next(_ids)}",
                    "external_customer_id": "alice",
                    "timestamp": TIMESTAMP,
                    "metadata": {"visitor": visitor, "tokens": 1},
                }
            )
        meter = await outpost.meter(external_customer_id="alice", meter_id="visitors")
        assert meter is not None and meter.consumed_units == 3


@pytest.mark.anyio
async def test_reads_a_last_meter_as_the_value_of_its_latest_event(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    configuration: dict[str, typing.Any],
    snapshots: dict[str, dict[str, typing.Any]],
) -> None:
    url, _ = redis_connection
    configuration["reducers"].append(
        {
            **configuration["reducers"][0],
            "id": "seats",
            "meters": [_meter("seats")],
            "aggregation": {"func": "last", "property": "seats"},
        }
    )
    snapshots["external:alice:seats"] = {
        **ALICE_SNAPSHOT,
        "count": 1,
        "sum": 0,
        "min": None,
        "max": None,
        "last": 10,
        "last_at": BUCKET - 1,
    }
    async with Outpost(url, client=polar_client) as outpost:

        async def track(seats: float, offset: int) -> None:
            at = EPOCH + datetime.timedelta(microseconds=BUCKET + offset)
            await outpost.track(
                {
                    "name": "seats_changed",
                    "external_id": f"event-{next(_ids)}",
                    "external_customer_id": "alice",
                    "timestamp": at.isoformat(),
                    "metadata": {"seats": seats},
                }
            )

        async def read() -> float:
            meter = await outpost.meter(external_customer_id="alice", meter_id="seats")
            assert meter is not None
            return meter.consumed_units

        assert await read() == 10
        # Older than Polar's last event: it changes nothing.
        await track(99, -600_000_000)
        assert await read() == 10
        await track(4.5, 2)
        await track(8, 1)
        assert await read() == 4.5
        # On a tie, the greatest value counts, as on Polar.
        await track(6, 2)
        await track(5, 2)
        assert await read() == 6


@pytest.mark.anyio
async def test_a_cold_read_waits_for_its_snapshot_as_long_as_snapshot_timeout(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
) -> None:
    url, _ = redis_connection
    async with Outpost(url, client=polar_client, snapshot_timeout=0.05) as outpost:
        with anyio.fail_after(1), pytest.raises(NotReadyError):
            await outpost.meter(external_customer_id="alice", meter_id="meter")


@pytest.mark.anyio
@pytest.mark.parametrize("snapshot_timeout", [float("nan"), float("inf"), -1])
async def test_refuses_a_snapshot_timeout_no_read_could_wait_out(
    polar_client: httpx2.AsyncClient, snapshot_timeout: float
) -> None:
    with pytest.raises(ValueError, match="finite and non-negative"):
        Outpost(
            "redis://localhost", client=polar_client, snapshot_timeout=snapshot_timeout
        )


@pytest.mark.anyio
async def test_concurrent_writers_count_a_repeated_event_once(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
) -> None:
    url, redis = redis_connection
    event: EventInput = {
        "name": "call",
        "external_customer_id": "alice",
        "timestamp": TIMESTAMP,
        "external_id": "same-id",
        "metadata": {"tokens": 1},
    }
    async with (
        Outpost(url, client=polar_client) as first,
        Outpost(url, client=polar_client) as second,
        anyio.create_task_group() as tasks,
    ):
        for outpost in [first, second] * 5:
            tasks.start_soon(outpost.track, event)
    assert (
        await redis.hget(
            "outpost:v1:org-1:state:external:alice:tokens", f"bucket:{BUCKET}:sum"
        )
        == b"1"
    )


@pytest.mark.anyio
async def test_snapshot_arrives_through_a_pull(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    changes: dict[str, typing.Any],
) -> None:
    url, redis = redis_connection
    key = "outpost:v1:org-1:state:external:alice:tokens"
    await redis.hset(
        key,
        mapping={
            "cold_until": BUCKET,
            "cold:sum": 100,
            f"bucket:{BUCKET}:sum": 7,
            f"bucket:{BUCKET + BUCKET_SIZE}:sum": 4,
        },
    )
    await _credit(redis, 0)
    async with (
        Outpost(url, client=polar_client) as owner,
        Outpost(url, client=polar_client) as reader,
    ):
        await reader.actor(external_customer_id="alice")
        await _deliver(
            owner,
            changes,
            {
                "reducer_id": "tokens",
                "customer_id": None,
                "external_customer_id": "alice",
                "version": 1791807000000000,
                "cold_until": 1791806700000000,
                "count": 2,
                "sum": 107,
                "min": 7,
                "max": 100,
            },
            {
                "reducer_id": "credits",
                "customer_id": None,
                "external_customer_id": "alice",
                "version": 1791807000000000,
                "cold_until": 1791807000000000,
                "count": 1,
                "sum": 200,
                "min": 200,
                "max": 200,
            },
        )
        meter = await reader.meter(external_customer_id="alice", meter_id="meter")
    assert meter is not None
    assert meter.consumed_units == 111
    assert meter.balance == 89
    assert await redis.hget(key, f"bucket:{BUCKET}:sum") is None
    assert await redis.hget(key, f"bucket:{BUCKET + BUCKET_SIZE}:sum") == b"4"


@pytest.mark.anyio
async def test_duplicate_and_older_snapshots(
    redis_connection: tuple[str, Redis],
) -> None:
    _, redis = redis_connection
    apply_snapshot = redis.register_script(APPLY_SNAPSHOT_SCRIPT)
    key = "outpost:v1:org-1:state:external:alice:tokens"
    args = [BUCKET, 20, 1, 10, 10, 10]
    await apply_snapshot(keys=[key], args=args)
    await apply_snapshot(keys=[key], args=args)
    await apply_snapshot(keys=[key], args=[BUCKET - BUCKET_SIZE, 30, 1, 999, 999, 999])
    await apply_snapshot(keys=[key], args=[BUCKET, 19, 1, 999, 999, 999])
    assert await redis.hget(key, "cold:sum") == b"10"
    await apply_snapshot(keys=[key], args=[BUCKET, 21, 0, 0, "", ""])
    assert await redis.hget(key, "cold:min") is None
    assert await redis.hget(key, "cold:max") is None


@pytest.mark.anyio
async def test_changes_nothing_for_an_older_snapshot_or_one_already_applied(
    redis_connection: tuple[str, Redis],
) -> None:
    _, redis = redis_connection
    apply_snapshot = redis.register_script(APPLY_SNAPSHOT_SCRIPT)
    key = "outpost:v1:org-1:state:external:alice:tokens"
    await redis.hset(key, mapping={"cold_until": BUCKET, "cold:sum": 10})
    await apply_snapshot(keys=[key], args=[BUCKET, 2, 2, 8, 3, 5])
    assert await apply_snapshot(keys=[key], args=[BUCKET, 1, 1, 1, 1, 1]) == []
    # Another SDK may format the same values differently.
    assert (
        await apply_snapshot(keys=[key], args=[BUCKET, 3, "2", "8.0", "3.0", "5"]) == []
    )
    assert await redis.hmget(key, "cold:sum", "snapshot_version") == [b"8", b"3"]
    assert await apply_snapshot(keys=[key], args=[BUCKET, 4, 3, 9, 3, 5]) != []


@pytest.mark.anyio
async def test_pulls_a_snapshot_once_for_the_whole_fleet(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    polar_requests: list[tuple[str, typing.Any]],
    changes: dict[str, typing.Any],
) -> None:
    url, redis = redis_connection
    key = "outpost:v1:org-1:state:external:alice:tokens"
    await redis.hset(key, mapping={"cold_until": BUCKET, "cold:sum": 10})
    await _credit(redis, 100)
    async with (
        Outpost(url, client=polar_client) as first,
        Outpost(url, client=polar_client) as second,
        Outpost(url, client=polar_client) as third,
    ):
        fleet = (first, second, third)
        for outpost in fleet:
            await outpost.actor(external_customer_id="alice")
        polar_requests.clear()
        changes["changes"].append(
            {
                "customer_id": None,
                "external_customer_id": "alice",
                "reducer_id": "tokens",
                "cold_until": BUCKET,
                "version": 1791807000000001,
                "count": 2,
                "sum": 8,
                "min": 3,
                "max": 5,
            }
        )
        async with anyio.create_task_group() as tasks:
            for outpost in fleet:
                tasks.start_soon(outpost._pull)
        assert len(_requested(polar_requests, "GET /v1/outpost/changes")) == 1
        for outpost in fleet:
            assert await _consumed(outpost) == 8


@pytest.mark.anyio
async def test_moves_the_cursor_once_a_page_is_applied(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    polar_requests: list[tuple[str, typing.Any]],
    changes: dict[str, typing.Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url, redis = redis_connection
    async with Outpost(url, client=polar_client) as outpost:
        await outpost._pull()
        applied = await redis.hget("outpost:v1:org-1:pull", "cursor")
        assert applied == f"{changes['cursor']}-0".encode()
        await redis.hset(
            "outpost:v1:org-1:state:external:alice:tokens",
            mapping={"cold_until": BUCKET, "cold:sum": 10},
        )
        assert outpost._apply_snapshot is not None
        monkeypatch.setattr(
            outpost,
            "_apply_snapshot",
            AsyncMock(
                wraps=outpost._apply_snapshot.__call__,
                side_effect=[RedisTimeoutError("Timeout"), DEFAULT],
            ),
        )
        await _deliver(outpost, changes, {**ALICE_SNAPSHOT, "reducer_id": "tokens"})
        assert await redis.hget("outpost:v1:org-1:pull", "cursor") == applied
        # Once the backoff ends, Polar serves the same change again from the same cursor.
        await redis.hdel("outpost:v1:org-1:pull", "retry_at")
        await _deliver(outpost, changes, {**ALICE_SNAPSHOT, "reducer_id": "tokens"})
        assert _requested(polar_requests, "GET /v1/outpost/changes")[-1] == (
            applied.decode()
        )
        assert (
            await redis.hget("outpost:v1:org-1:state:external:alice:tokens", "cold:sum")
            == b"3"
        )
        assert await redis.hget("outpost:v1:org-1:pull", "cursor") != applied
        assert outpost.connected


@pytest.mark.anyio
async def test_skips_a_pulled_snapshot_of_a_customer_nobody_reads(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    changes: dict[str, typing.Any],
) -> None:
    url, redis = redis_connection
    async with Outpost(url, client=polar_client) as outpost:
        await _deliver(outpost, changes, {**ALICE_SNAPSHOT, "reducer_id": "tokens"})
    assert not await redis.exists("outpost:v1:org-1:state:external:alice:tokens")


@pytest.mark.anyio
async def test_keeps_two_organizations_apart_on_one_redis(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    changes: dict[str, typing.Any],
) -> None:
    url, redis = redis_connection
    key = "outpost:v1:org-1:state:external:alice:tokens"
    await redis.hset(key, mapping={"cold_until": BUCKET, "cold:sum": 10})
    await _credit(redis, 100)
    async with (
        Outpost(url, client=polar_client) as first,
        httpx2.AsyncClient(
            base_url=polar_client.base_url,
            headers={"Authorization": "Bearer org-2-token"},
            transport=polar_client._transport,
        ) as org_2_client,
    ):
        await first.actor(external_customer_id="alice")
        async with Outpost(url, client=org_2_client) as second:
            changes["reset"] = True
            await second._pull()
        assert await redis.hget(key, "cold_until") == str(BUCKET).encode()
        cursor = await redis.hget("outpost:v1:org-1:pull", "cursor")
        assert cursor is not None
        assert await redis.hget("outpost:v1:org-2:pull", "cursor") != cursor
        assert await _consumed(first) == 10


@pytest.mark.anyio
async def test_serves_a_state_a_reset_left_unconfirmed_while_polar_confirms_it(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
    changes: dict[str, typing.Any],
    meter_usage: dict[str, typing.Any],
) -> None:
    url, redis = redis_connection
    key = "outpost:v1:org-1:state:external:alice:tokens"
    await redis.hset(key, mapping={"cold_until": BUCKET, "cold:sum": 10})
    await _credit(redis, 100)
    async with Outpost(url, client=polar_client) as outpost:
        await outpost.actor(external_customer_id="alice")
        snapshots["external:alice:tokens"] = ALICE_SNAPSHOT
        snapshots["external:alice:credits"] = ALICE_CREDITS
        changes["reset"] = True
        await outpost._pull()
        assert meter_usage["batches"] == []
        assert await _consumed(outpost) == 10
        with anyio.fail_after(1):
            while await _consumed(outpost) != 3:
                await anyio.lowlevel.checkpoint()
        await outpost.flush()
        asked = len(meter_usage["batches"])
        await _consumed(outpost)
        await outpost.flush()
        assert len(meter_usage["batches"]) == asked


@pytest.mark.anyio
async def test_asks_polar_again_for_a_snapshot_it_asked_for_before_a_reset(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
    changes: dict[str, typing.Any],
    polar_requests: list[tuple[str, typing.Any]],
) -> None:
    url, _ = redis_connection
    snapshots["external:alice:tokens"] = {**ALICE_SNAPSHOT, "delay": 0.1}
    snapshots["external:alice:credits"] = ALICE_CREDITS

    def asked() -> int:
        return sum(
            1
            for route, body in polar_requests
            if route == "POST /v1/outpost/meter-usage"
            and body["reducer_id"] == "tokens"
        )

    async with Outpost(url, client=polar_client) as outpost:
        async with anyio.create_task_group() as group:
            group.start_soon(
                functools.partial(outpost.actor, external_customer_id="alice")
            )
            with anyio.fail_after(1):
                while not asked():
                    await anyio.lowlevel.checkpoint()
            changes["reset"] = True
            await outpost._pull()
        await outpost.flush()
        await _consumed(outpost)
        await outpost.flush()
        assert asked() == 2


@pytest.mark.anyio
async def test_releases_an_older_flush_when_a_newer_one_starts(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
    polar_requests: list[tuple[str, typing.Any]],
) -> None:
    url, _ = redis_connection
    snapshots["external:alice:tokens"] = {**ALICE_SNAPSHOT, "delay": 0.5}
    snapshots["external:alice:credits"] = ALICE_CREDITS
    done: list[str] = []

    async def flush(name: str) -> None:
        await outpost.flush()
        done.append(name)

    async with Outpost(url, client=polar_client) as outpost:
        async with anyio.create_task_group() as group:
            group.start_soon(
                functools.partial(outpost.actor, external_customer_id="alice")
            )
            with anyio.fail_after(1):
                while not any(
                    route == "POST /v1/outpost/meter-usage"
                    for route, _ in polar_requests
                ):
                    await anyio.lowlevel.checkpoint()
            group.start_soon(flush, "older")
            await anyio.sleep(0.05)
            group.start_soon(flush, "newer")
            await anyio.sleep(0.1)
            assert done == ["older"]
        assert done == ["older", "newer"]


@pytest.mark.anyio
async def test_reads_a_customer_polar_no_longer_knows_after_a_reset_as_unknown(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
    changes: dict[str, typing.Any],
) -> None:
    url, redis = redis_connection
    key = "outpost:v1:org-1:state:external:alice:tokens"
    await redis.hset(key, mapping={"cold_until": BUCKET, "cold:sum": 10})
    await _credit(redis, 100)
    async with Outpost(url, client=polar_client) as outpost:
        await outpost.actor(external_customer_id="alice")
        snapshots["external:alice:tokens"] = {
            **ALICE_SNAPSHOT,
            "customer_exists": False,
        }
        snapshots["external:alice:credits"] = {
            **ALICE_CREDITS,
            "customer_exists": False,
        }
        changes["reset"] = True
        await outpost._pull()
        with anyio.fail_after(1):
            while (
                await outpost.meter(external_customer_id="alice", meter_id="meter")
                is not None
            ):
                await anyio.lowlevel.checkpoint()


@pytest.mark.anyio
async def test_asks_polar_again_on_the_next_read_for_a_state_it_could_not_revalidate(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
    changes: dict[str, typing.Any],
    meter_usage: dict[str, typing.Any],
) -> None:
    url, redis = redis_connection
    key = "outpost:v1:org-1:state:external:alice:tokens"
    await redis.hset(key, mapping={"cold_until": BUCKET, "cold:sum": 10})
    await _credit(redis, 100)
    async with Outpost(url, client=polar_client) as outpost:
        await outpost.actor(external_customer_id="alice")
        meter_usage["status"] = 503
        changes["reset"] = True
        await outpost._pull()
        assert await _consumed(outpost) == 10
        await outpost.flush()
        meter_usage["status"] = 200
        snapshots["external:alice:tokens"] = ALICE_SNAPSHOT
        snapshots["external:alice:credits"] = ALICE_CREDITS
        with anyio.fail_after(1):
            while await _consumed(outpost) != 3:
                await anyio.lowlevel.checkpoint()


@pytest.mark.anyio
async def test_fetches_the_configuration_again_when_polar_changed_it(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    configuration: dict[str, typing.Any],
    snapshots: dict[str, dict[str, typing.Any]],
    changes: dict[str, typing.Any],
) -> None:
    url, _ = redis_connection
    async with Outpost(url, client=polar_client) as outpost:
        configuration["reducers"].append(
            {
                **configuration["reducers"][0],
                "id": "requests",
                "meters": [_meter("requests")],
            }
        )
        changes["configuration_changed"] = True
        await outpost._pull()
        snapshots["external:alice:requests"] = ALICE_SNAPSHOT
        assert (
            await outpost.meter(meter_id="requests", external_customer_id="alice")
            is not None
        )


@pytest.mark.anyio
async def test_reads_the_configuration_another_instance_kept_in_redis_without_asking_polar(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    polar_requests: list[tuple[str, typing.Any]],
) -> None:
    url, _ = redis_connection
    async with Outpost(url, client=polar_client), Outpost(url, client=polar_client):
        pass
    assert len(_requested(polar_requests, "GET /v1/outpost/configuration")) == 1


@pytest.mark.anyio
async def test_configuration_cache_follows_wif_resource_across_token_rotation(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    polar_requests: list[tuple[str, typing.Any]],
) -> None:
    url, _ = redis_connection
    del polar_client.headers["authorization"]
    for platform, token, expected_requests in (
        ("first", "test-token", 1),
        ("first", "other-token", 1),
        ("second", "org-2-token", 2),
    ):
        identity = WorkloadIdentity(
            platform_id=platform,
            organization_external_id="acme",
            provider=lambda _: "id",
        )
        auth = AsyncExchange(identity, polar_client)
        auth.state.cached = (token, float("inf"))
        polar_client.auth = auth
        async with Outpost(url, client=polar_client):
            assert (
                len(_requested(polar_requests, "GET /v1/outpost/configuration"))
                == expected_requests
            )


@pytest.mark.anyio
async def test_reloads_the_configuration_another_instance_pulled(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    configuration: dict[str, typing.Any],
    snapshots: dict[str, dict[str, typing.Any]],
    changes: dict[str, typing.Any],
    polar_requests: list[tuple[str, typing.Any]],
    clock: types.SimpleNamespace,
) -> None:
    url, _ = redis_connection
    async with (
        Outpost(url, client=polar_client) as puller,
        Outpost(url, client=polar_client) as other,
    ):
        configuration["reducers"].append(
            {
                **configuration["reducers"][0],
                "id": "requests",
                "meters": [_meter("requests")],
            }
        )
        changes["configuration_changed"] = True
        await puller._pull()
        clock.elapsed += 30
        snapshots["external:alice:requests"] = ALICE_SNAPSHOT
        assert (
            await other.meter(meter_id="requests", external_customer_id="alice")
            is not None
        )
    assert len(_requested(polar_requests, "GET /v1/outpost/configuration")) == 2


@pytest.mark.anyio
async def test_reloads_a_configuration_another_instance_pulled_while_this_one_started(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    configuration: dict[str, typing.Any],
    snapshots: dict[str, dict[str, typing.Any]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url, redis = redis_connection
    outpost = Outpost(url, client=polar_client)
    configure = outpost._configure

    async def configure_then_publish(
        source: typing.Literal["redis", "polar", "either"] = "either",
    ) -> bool:
        configured = await configure(source)
        if source != "either":
            return configured
        # Another instance pulls a new configuration before this one reads the pull hash.
        configuration["reducers"].append(
            {
                **configuration["reducers"][0],
                "id": "requests",
                "meters": [_meter("requests")],
            }
        )
        [stored] = await redis.keys("outpost:v1:configuration:*")
        await redis.set(stored, json.dumps(configuration))
        await redis.set("outpost:v1:org-1:configuration", json.dumps(configuration))
        await redis.hincrby("outpost:v1:org-1:pull", "configuration", 1)
        return configured

    monkeypatch.setattr(outpost, "_configure", configure_then_publish)
    async with Outpost(url, client=polar_client), outpost:
        snapshots["external:alice:requests"] = ALICE_SNAPSHOT
        assert (
            await outpost.meter(meter_id="requests", external_customer_id="alice")
            is not None
        )


@pytest.mark.anyio
async def test_keeps_its_configuration_while_the_stored_one_is_gone_without_asking_polar(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    configuration_status: dict[str, float],
    polar_requests: list[tuple[str, typing.Any]],
    clock: types.SimpleNamespace,
) -> None:
    url, redis = redis_connection
    await redis.hset(
        "outpost:v1:org-1:state:external:alice:tokens",
        mapping={"cold_until": BUCKET, "cold:sum": 10},
    )
    await _credit(redis, 100)
    async with Outpost(url, client=polar_client) as outpost:
        [stored] = await redis.keys("outpost:v1:configuration:*")
        await redis.delete(stored, "outpost:v1:org-1:configuration")
        await redis.hincrby("outpost:v1:org-1:pull", "configuration", 1)
        configuration_status["status"] = 503
        clock.elapsed += 30
        assert await _consumed(outpost) == 10
    assert len(_requested(polar_requests, "GET /v1/outpost/configuration")) == 1


@pytest.mark.anyio
async def test_keeps_the_organizations_configuration_a_pull_wrote_while_another_instance_started(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    configuration: dict[str, typing.Any],
    configuration_status: dict[str, float],
    changes: dict[str, typing.Any],
    polar_requests: list[tuple[str, typing.Any]],
) -> None:
    url, redis = redis_connection
    async with (
        httpx2.AsyncClient(
            base_url=polar_client.base_url,
            headers={"Authorization": "Bearer other-token"},
            transport=polar_client._transport,
        ) as other_client,
        Outpost(url, client=polar_client) as puller,
    ):
        started = anyio.Event()
        done = anyio.Event()

        async def start_another() -> None:
            async with Outpost(url, client=other_client):
                started.set()
                await done.wait()

        configuration_status["delay"] = 0.1
        async with anyio.create_task_group() as group:
            group.start_soon(start_another)
            with anyio.fail_after(1):
                while (
                    len(_requested(polar_requests, "GET /v1/outpost/configuration")) < 2
                ):
                    await anyio.lowlevel.checkpoint()
            configuration_status["delay"] = 0
            configuration["reducers"].append(
                {
                    **configuration["reducers"][0],
                    "id": "requests",
                    "meters": [_meter("requests")],
                }
            )
            changes["configuration_changed"] = True
            await puller._pull()
            with anyio.fail_after(1):
                await started.wait()
            done.set()
        stored = await redis.get("outpost:v1:org-1:configuration")
        assert stored is not None
        reducers = json.loads(stored)["reducers"]
        assert "requests" in [reducer["id"] for reducer in reducers]


@pytest.mark.anyio
async def test_reloads_a_configuration_another_token_of_the_organization_pulled(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    configuration: dict[str, typing.Any],
    snapshots: dict[str, dict[str, typing.Any]],
    changes: dict[str, typing.Any],
) -> None:
    url, _ = redis_connection
    async with (
        httpx2.AsyncClient(
            base_url=polar_client.base_url,
            headers={"Authorization": "Bearer other-token"},
            transport=polar_client._transport,
        ) as other_client,
        Outpost(url, client=polar_client) as puller,
        Outpost(url, client=other_client) as other,
    ):
        configuration["reducers"].append(
            {
                **configuration["reducers"][0],
                "id": "requests",
                "meters": [_meter("requests")],
            }
        )
        changes["configuration_changed"] = True
        await puller._pull()
        snapshots["external:alice:requests"] = ALICE_SNAPSHOT
        assert (
            await other.meter(meter_id="requests", external_customer_id="alice")
            is not None
        )


@pytest.mark.anyio
async def test_sends_the_fleets_telemetry_in_one_relay_of_each_kind_after_a_pull(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    telemetry_requests: list[tuple[str, bytes]],
) -> None:
    url, redis = redis_connection
    pool = _fake_redis_pool(
        redis.connection_pool.connection_kwargs["server"], decode_responses=True
    )
    async with (
        Redis.from_pool(pool) as relay_redis,
        Outpost(relay_redis, client=polar_client) as first,
        Outpost(url, client=polar_client) as second,
        Outpost(url, client=polar_client) as third,
    ):
        for index, outpost in enumerate((first, second, third)):
            outpost._telemetry_buffer.add("spans", f"spans-{index};".encode() + b"\xff")
            outpost._telemetry_buffer.add("metrics", f"metrics-{index};".encode())
            await outpost.flush_telemetry()
        await first._pull()
        await first.flush()
        assert telemetry_requests == [
            ("/v1/outpost/telemetry", b"spans-0;\xffspans-1;\xffspans-2;\xff"),
            ("/v1/outpost/telemetry/metrics", b"metrics-0;metrics-1;metrics-2;"),
        ]


@pytest.mark.anyio
async def test_keeps_the_fleets_telemetry_for_the_next_pull_when_polar_fails_the_relay(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    telemetry_requests: list[tuple[str, bytes]],
    telemetry_status: dict[str, float],
) -> None:
    url, _ = redis_connection
    async with Outpost(url, client=polar_client) as outpost:
        outpost._telemetry_buffer.add("spans", b"spans;")
        outpost._telemetry_buffer.add("metrics", b"metrics;")
        await outpost.flush_telemetry()
        telemetry_status["status"] = 503
        await outpost._pull()
        await outpost.flush()
        telemetry_status["status"] = 200
        telemetry_requests.clear()
        await outpost._pull()
        await outpost.flush()
        assert telemetry_requests == [
            ("/v1/outpost/telemetry", b"spans;"),
            ("/v1/outpost/telemetry/metrics", b"metrics;"),
        ]


@pytest.mark.anyio
async def test_lets_a_read_that_waits_for_a_pull_go_before_the_telemetry_relay_ends(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    telemetry_requests: list[tuple[str, bytes]],
    telemetry_status: dict[str, float],
) -> None:
    url, redis = redis_connection
    await redis.hset(
        "outpost:v1:org-1:state:external:alice:tokens",
        mapping={"cold_until": BUCKET, "cold:sum": 10},
    )
    await _credit(redis, 100)
    async with Outpost(url, client=polar_client, snapshot_timeout=2) as outpost:
        outpost._telemetry_buffer.add("spans", b"spans;")
        await outpost.flush_telemetry()
        telemetry_status["delay"] = 0.5
        started = anyio.current_time()
        assert await _consumed(outpost) == 10
        assert anyio.current_time() - started < 0.3
        await outpost.flush()
    assert len(telemetry_requests) == 1


@pytest.mark.anyio
async def test_keeps_the_exports_written_while_a_relay_is_in_flight(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    telemetry_requests: list[tuple[str, bytes]],
    telemetry_status: dict[str, float],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url, redis = redis_connection
    monkeypatch.setattr("polar.outpost.client.TELEMETRY_CAP", 3)
    async with Outpost(url, client=polar_client) as outpost:
        for index in range(3):
            outpost._telemetry_buffer.add("spans", f"old-{index};".encode())
        await outpost.flush_telemetry()
        telemetry_status["delay"] = 0.2
        async with anyio.create_task_group() as tasks:
            tasks.start_soon(outpost._pull)
            with anyio.fail_after(1):
                while not telemetry_requests:
                    await anyio.sleep(0.01)
            outpost._telemetry_buffer.add("spans", b"new;")
            await outpost.flush_telemetry()
        await outpost.flush()
        assert await redis.lrange("outpost:v1:org-1:telemetry:spans", 0, -1) == [
            b"new;"
        ]


@pytest.mark.anyio
async def test_keeps_its_telemetry_for_the_next_flush_when_redis_fails_the_write(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url, redis = redis_connection
    spans = "outpost:v1:org-1:telemetry:spans"

    async def fail(*args: object) -> None:
        raise RedisConnectionError("Connection closed by server.")

    async with Outpost(url, client=polar_client) as outpost:
        assert outpost._redis is not None
        monkeypatch.setattr(outpost._redis, "evalsha", fail)
        outpost._telemetry_buffer.add("spans", b"spans;")
        await outpost.flush_telemetry()
        assert await redis.llen(spans) == 0
        monkeypatch.delattr(outpost._redis, "evalsha")
        await outpost.flush_telemetry()
        assert await redis.lrange(spans, 0, -1) == [b"spans;"]


@pytest.mark.anyio
async def test_marks_the_spans_its_sample_keeps_with_the_sample_rate(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
    exported_spans: list[ReadableSpan],
) -> None:
    url, _ = redis_connection
    snapshots["external:alice:tokens"] = ALICE_SNAPSHOT
    snapshots["external:alice:credits"] = ALICE_CREDITS
    async with Outpost(url, client=polar_client) as outpost:
        await outpost.meter(external_customer_id="alice", meter_id="meter")
    assert exported_spans
    for span in exported_spans:
        assert span.context is not None
        expected = 10 if is_sampled(span.context.trace_id) else None
        assert (span.attributes or {}).get(SAMPLE_RATE_ATTRIBUTE) == expected


@pytest.mark.anyio
async def test_pulls_in_the_background_once_due_and_waits_for_it_once_stale(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
    polar_requests: list[tuple[str, typing.Any]],
    clock: types.SimpleNamespace,
) -> None:
    url, _ = redis_connection
    snapshots["external:alice:tokens"] = ALICE_SNAPSHOT
    snapshots["external:alice:credits"] = ALICE_CREDITS

    async with Outpost(url, client=polar_client) as outpost:
        await _consumed(outpost)
        polar_requests.clear()
        clock.elapsed += 30
        await _consumed(outpost)
        await outpost.flush()
        assert _pulls(polar_requests) == 1
        clock.elapsed += 60
        await _consumed(outpost)
        assert _pulls(polar_requests) == 2
        assert outpost._pulling is None


@pytest.mark.anyio
async def test_applies_a_pulled_pages_customers_side_by_side(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    changes: dict[str, typing.Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url, redis = redis_connection
    customers = [f"customer-{index}" for index in range(10)]
    for customer in customers:
        await redis.hset(
            f"outpost:v1:org-1:state:external:{customer}:tokens", "cold:sum", 0
        )
    receive = Outpost._receive_snapshot

    async def slow(outpost: Outpost, *args: typing.Any, **kwargs: typing.Any) -> bool:
        await anyio.sleep(0.05)
        return await receive(outpost, *args, **kwargs)

    monkeypatch.setattr(Outpost, "_receive_snapshot", slow)
    async with Outpost(url, client=polar_client) as outpost:
        started = anyio.current_time()
        await _deliver(
            outpost,
            changes,
            *(
                {
                    **ALICE_SNAPSHOT,
                    "reducer_id": "tokens",
                    "external_customer_id": customer,
                    "cold_until": BUCKET,
                    "sum": 1,
                }
                for customer in customers
            ),
        )
        assert anyio.current_time() - started < 0.25
    for customer in customers:
        key = f"outpost:v1:org-1:state:external:{customer}:tokens"
        assert await redis.hget(key, "cold:sum") == b"1"


@pytest.mark.anyio
async def test_waits_for_a_stale_pull_at_most_its_snapshot_timeout(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
    clock: types.SimpleNamespace,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url, _ = redis_connection
    snapshots["external:alice:tokens"] = ALICE_SNAPSHOT
    snapshots["external:alice:credits"] = ALICE_CREDITS

    async def slow_pull(outpost: Outpost, *args: typing.Any) -> None:
        await anyio.sleep(2)

    async with Outpost(url, client=polar_client) as outpost:
        await _consumed(outpost)
        monkeypatch.setattr(Outpost, "_pull_changes", slow_pull)
        clock.elapsed += 60
        started = anyio.current_time()
        assert await _consumed(outpost) == 3
        assert anyio.current_time() - started < 1


@pytest.mark.anyio
async def test_backs_off_after_a_failed_pull_and_serves_reads_meanwhile(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
    polar_requests: list[tuple[str, typing.Any]],
    changes: dict[str, typing.Any],
    clock: types.SimpleNamespace,
) -> None:
    url, _ = redis_connection
    snapshots["external:alice:tokens"] = ALICE_SNAPSHOT
    snapshots["external:alice:credits"] = ALICE_CREDITS

    async with Outpost(url, client=polar_client) as outpost:
        assert await _consumed(outpost) == 3
        polar_requests.clear()
        changes["status"] = 503
        clock.elapsed += 60
        assert await _consumed(outpost) == 3
        assert _pulls(polar_requests) == 1
        # Within the backoff, a read neither waits for nor starts a pull.
        assert await _consumed(outpost) == 3
        assert _pulls(polar_requests) == 1
        clock.elapsed += 1
        assert await _consumed(outpost) == 3
        if outpost._pulling is not None:
            await outpost._pulling.wait()
        assert _pulls(polar_requests) == 2
        # The second failure waits twice as long.
        clock.elapsed += 1
        assert await _consumed(outpost) == 3
        assert _pulls(polar_requests) == 2
        clock.elapsed += 1
        changes["status"] = 200
        assert await _consumed(outpost) == 3
        if outpost._pulling is not None:
            await outpost._pulling.wait()
        assert _pulls(polar_requests) == 3
        assert outpost.connected


@pytest.mark.anyio
async def test_waits_for_a_backoff_another_instance_set(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    polar_requests: list[tuple[str, typing.Any]],
) -> None:
    url, redis = redis_connection
    async with Outpost(url, client=polar_client) as outpost:
        polar_requests.clear()
        await redis.hset(
            "outpost:v1:org-1:pull", "retry_at", int(time.time() * 1000) + 1000
        )
        await outpost._pull()
        assert _requested(polar_requests, "GET /v1/outpost/changes") == []


@pytest.mark.anyio
async def test_holds_the_whole_fleet_back_after_a_failed_pull(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
    polar_requests: list[tuple[str, typing.Any]],
    changes: dict[str, typing.Any],
    clock: types.SimpleNamespace,
) -> None:
    url, _ = redis_connection
    snapshots["external:alice:tokens"] = ALICE_SNAPSHOT
    snapshots["external:alice:credits"] = ALICE_CREDITS

    async with (
        Outpost(url, client=polar_client) as first,
        Outpost(url, client=polar_client) as second,
    ):
        for outpost in (first, second):
            assert await _consumed(outpost) == 3
        polar_requests.clear()
        changes["status"] = 503
        clock.elapsed += 60
        await first._pull()
        assert _pulls(polar_requests) == 1
        # Another instance, and one that starts meanwhile, wait for the same backoff.
        async with Outpost(url, client=polar_client) as third:
            for outpost in (second, third):
                assert await _consumed(outpost) == 3
            assert _pulls(polar_requests) == 1
        # Once it ends, a read starts the next pull without waiting for it.
        clock.elapsed += 1
        assert await _consumed(second) == 3
        assert second._pulling is not None


@pytest.mark.anyio
async def test_reads_again_once_redis_reconnects(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
) -> None:
    url, redis = redis_connection
    server: FakeServer = redis.connection_pool.connection_kwargs["server"]
    key = "outpost:v1:org-1:state:external:alice:tokens"
    await redis.hset(key, mapping={"cold_until": BUCKET, "cold:sum": 1})
    await _credit(redis, 100)
    async with Outpost(url, client=polar_client) as outpost:
        assert await _consumed(outpost) == 1
        server.connected = False
        with pytest.raises(UnavailableRedisError):
            await _consumed(outpost)
        server.connected = True
        await redis.hset(key, "cold:sum", 2)

        async def reconnected() -> bool:
            return outpost.connected

        await _wait_for(reconnected)
        assert await _consumed(outpost) == 2


@pytest.mark.anyio
async def test_asks_polar_only_while_the_shared_redis_has_no_snapshot(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
    polar_requests: list[tuple[str, typing.Any]],
) -> None:
    url, _ = redis_connection
    snapshots["external:alice:tokens"] = ALICE_SNAPSHOT
    snapshots["external:alice:credits"] = ALICE_CREDITS
    async with Outpost(url, client=polar_client, snapshot_timeout=1) as first:
        assert await _consumed(first) == 3
        async with Outpost(url, client=polar_client, snapshot_timeout=1) as second:
            assert await _consumed(second) == 3
    assert sorted(
        body["reducer_id"]
        for body in _requested(polar_requests, "POST /v1/outpost/meter-usage")
    ) == ["credits", "tokens"]


@pytest.mark.anyio
async def test_keeps_the_cold_fetch_lock_another_instance_took_once_its_own_expired(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
) -> None:
    url, redis = redis_connection
    snapshots["external:alice:tokens"] = {**ALICE_SNAPSHOT, "delay": 0.1}
    snapshots["external:alice:credits"] = ALICE_CREDITS
    lock = "outpost:v1:org-1:cold:lock"
    read: list[int | float] = []

    async def consume(outpost: Outpost) -> None:
        read.append(await _consumed(outpost))

    async with Outpost(url, client=polar_client, snapshot_timeout=1) as outpost:
        async with anyio.create_task_group() as tasks:
            tasks.start_soon(consume, outpost)
            with anyio.fail_after(1):
                while not await redis.exists(lock):
                    await anyio.sleep(0.01)
            await redis.set(lock, "other")
        assert read == [3]
        with anyio.fail_after(1):
            while outpost._requesting:
                await anyio.sleep(0.01)
        assert await redis.get(lock) == b"other"


@pytest.mark.anyio
async def test_lets_one_instance_of_the_fleet_ask_polar_for_a_cold_customer(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
    polar_requests: list[tuple[str, typing.Any]],
) -> None:
    url, _ = redis_connection
    snapshots["external:alice:tokens"] = {**ALICE_SNAPSHOT, "delay": 0.1}
    snapshots["external:alice:credits"] = {**ALICE_CREDITS, "delay": 0.1}
    read: list[int | float] = []

    async def consume(outpost: Outpost) -> None:
        read.append(await _consumed(outpost))

    async with (
        Outpost(url, client=polar_client, snapshot_timeout=1) as first,
        Outpost(url, client=polar_client, snapshot_timeout=1) as second,
        Outpost(url, client=polar_client, snapshot_timeout=1) as third,
        anyio.create_task_group() as tasks,
    ):
        for outpost in (first, second, third):
            tasks.start_soon(consume, outpost)
    assert read == [3, 3, 3]
    assert len(_requested(polar_requests, "POST /v1/outpost/meter-usage")) == 2


@pytest.mark.anyio
async def test_independent_reducers_concurrent_statistics_and_meter_credits(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    configuration: dict[str, typing.Any],
) -> None:
    url, redis = redis_connection
    configuration["reducers"][0]["meters"].append(_meter("shared"))
    configuration["reducers"] += [
        {
            "id": "average",
            "kind": "usage",
            "meters": [_meter("average-meter")],
            "filter": {"conjunction": "and", "clauses": []},
            "aggregation": {"func": "avg", "property": "tokens"},
        },
        {
            **configuration["reducers"][1],
            "id": "shared-credits",
            "meters": [_meter("shared")],
        },
    ]
    apply_snapshot = redis.register_script(APPLY_SNAPSHOT_SCRIPT)

    async def seal(
        reducer_id: str, cutoff: int, version: int, *statistics: int
    ) -> None:
        identity = f"external:alice:{reducer_id}"
        await apply_snapshot(
            keys=[f"outpost:v1:org-1:state:{identity}"],
            args=[cutoff, version, *statistics],
        )

    for reducer_id in ("tokens", "average"):
        await seal(reducer_id, BUCKET, 20, 2, 20, 5, 15)
    await seal("tokens", BUCKET, 19, 1, 999, 999, 999)
    await seal("credits", BUCKET, 20, 1, 100, 100, 100)
    await seal("shared-credits", BUCKET, 20, 1, 200, 200, 200)
    identity = "external:alice:tokens"
    async with (
        Outpost(url, client=polar_client) as first,
        Outpost(url, client=polar_client) as second,
    ):
        await first.actor(external_customer_id="alice")
        await second.actor(external_customer_id="alice")

        events: list[EventInput] = []

        async def emit(writer: Outpost, value: int) -> None:
            for _ in range(10):
                event = _usage(f"event-{next(_ids)}", value)
                events.append(event)
                await writer.track(event)

        async with anyio.create_task_group() as tasks:
            tasks.start_soon(emit, first, 2)
            tasks.start_soon(emit, second, 8)
        meter = await first.meter(external_customer_id="alice", meter_id="meter")
        shared = await first.meter(external_customer_id="alice", meter_id="shared")
        average = await first.meter(
            external_customer_id="alice", meter_id="average-meter"
        )
        assert (
            meter is not None
            and meter.consumed_units == 120
            and meter.credited_units == 100
        )
        assert (
            shared is not None
            and shared.consumed_units == 120
            and shared.credited_units == 200
        )
        assert average is not None and average.consumed_units == pytest.approx(120 / 22)
        assert await redis.hmget(
            f"outpost:v1:org-1:state:{identity}",
            *(f"bucket:{BUCKET}:{name}" for name in ("count", "sum", "min", "max")),
        ) == [b"20", b"100", b"2", b"8"]
        await first.on_ack(events)
        await first.track(
            {
                "name": "call",
                "external_id": f"event-{next(_ids)}",
                "external_customer_id": "alice",
                "timestamp": "2026-10-12T12:05:00Z",
                "metadata": {"tokens": 4},
            }
        )
        event_ids = [typing.cast(str, event["external_id"]) for event in events]
        await apply_snapshot(
            keys=[
                f"outpost:v1:org-1:state:{identity}",
                f"outpost:v1:org-1:pending:{identity}:{BUCKET}",
                f"outpost:v1:org-1:settled:{identity}:{BUCKET}",
            ],
            args=[
                BUCKET + BUCKET_SIZE,
                21,
                22,
                120,
                2,
                15,
                "",
                "",
                "g",
                BUCKET,
                len(event_ids),
                *event_ids,
                len(event_ids),
                *event_ids,
            ],
        )
        await seal("credits", BUCKET + BUCKET_SIZE, 21, 2, 150, 50, 100)
        # Every event in the bucket is confirmed: Polar counts it, the local copy is gone.
        assert (
            await redis.hget(
                f"outpost:v1:org-1:state:{identity}", f"bucket:{BUCKET}:sum"
            )
            is None
        )
        assert (
            await redis.hget(
                "outpost:v1:org-1:state:external:alice:average", f"bucket:{BUCKET}:sum"
            )
            == b"100"
        )
        meter = await first.meter(external_customer_id="alice", meter_id="meter")
        average = await first.meter(
            external_customer_id="alice", meter_id="average-meter"
        )
        shared = await first.meter(external_customer_id="alice", meter_id="shared")
        assert meter is not None and meter.consumed_units == 124 and meter.balance == 26
        assert average is not None and average.consumed_units == pytest.approx(124 / 23)
        assert shared is not None and shared.credited_units == 200
        assert await redis.exists("outpost:v1:org-1:state:customer:alice:tokens") == 0


# Polar seals a bucket with what it has ingested so far; the local events it has not received
# yet stay counted as pending until Polar confirms them (PLR-329).
async def _seal(redis: Redis, cutoff: int, count: int = 0, total: int = 0) -> None:
    identity = "external:alice:tokens"
    await redis.register_script(APPLY_SNAPSHOT_SCRIPT)(
        keys=[f"outpost:v1:org-1:state:{identity}"],
        args=[
            cutoff,
            cutoff + 1,
            count,
            total,
            "",
            "",
        ],
    )
    await _credit(redis, 100)


def _usage(external_id: str, tokens: int, timestamp: str = TIMESTAMP) -> EventInput:
    return {
        "name": "call",
        "external_customer_id": "alice",
        "external_id": external_id,
        "timestamp": timestamp,
        "metadata": {"tokens": tokens},
    }


async def _consumed(outpost: Outpost) -> int | float:
    meter = await outpost.meter(external_customer_id="alice", meter_id="meter")
    assert meter is not None
    return meter.consumed_units


@pytest.mark.anyio
async def test_keeps_local_events_when_bucket_goes_cold(
    redis_connection: tuple[str, Redis], polar_client: httpx2.AsyncClient
) -> None:
    url, redis = redis_connection
    await _seal(redis, BUCKET)
    async with Outpost(url, client=polar_client) as outpost:
        await outpost.actor(external_customer_id="alice")
        for index in range(10):
            await outpost.track(_usage(f"event-{index}", 10))
        assert await _consumed(outpost) == 100
        await _seal(redis, BUCKET + BUCKET_SIZE)
        assert await _consumed(outpost) == 100


@pytest.mark.anyio
async def test_counts_a_late_write_into_a_cold_bucket(
    redis_connection: tuple[str, Redis], polar_client: httpx2.AsyncClient
) -> None:
    url, redis = redis_connection
    await _seal(redis, BUCKET)
    async with Outpost(url, client=polar_client) as outpost:
        await outpost.actor(external_customer_id="alice")
        await _seal(redis, BUCKET + BUCKET_SIZE)
        await outpost.track(_usage("late", 5))
        assert await _consumed(outpost) == 5


@pytest.mark.anyio
async def test_counts_an_event_replayed_into_a_sealed_bucket_once_polar_acknowledges_it_again(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
    changes: dict[str, typing.Any],
    ingested: set[str],
) -> None:
    url, redis = redis_connection
    await _seal(redis, BUCKET)
    async with Outpost(url, client=polar_client) as outpost:
        await outpost.actor(external_customer_id="alice")
        event = _usage("replayed", 10)
        await outpost.track(event)
        await outpost.on_ack([event])
        ingested.add("replayed")
        sealing = _sealing(1, 10)
        snapshots["external:alice:tokens"] = sealing
        await _deliver(outpost, changes, sealing)
        # Simulate settled TTL expiry before replay.
        await redis.delete(f"outpost:v1:org-1:settled:external:alice:tokens:{BUCKET}")
        await outpost.track(event)
        assert await _consumed(outpost) == 20
        snapshots["external:alice:tokens"] = {
            **sealing,
            "version": sealing["version"] + 1,
        }
        await outpost.on_ack([event])
        await outpost.flush()
        assert await _consumed(outpost) == 10


@pytest.mark.anyio
async def test_counts_an_event_replayed_into_a_hot_bucket_once_polar_acknowledged_it(
    redis_connection: tuple[str, Redis], polar_client: httpx2.AsyncClient
) -> None:
    url, redis = redis_connection
    await _seal(redis, BUCKET)
    async with Outpost(url, client=polar_client) as outpost:
        await outpost.actor(external_customer_id="alice")
        # Settled ids live until their bucket ends, on Redis's clock.
        event = _usage("replayed", 10, datetime.datetime.now(datetime.UTC).isoformat())
        await outpost.track(event)
        await outpost.on_ack([event])
        await outpost.track(event)
        assert await _consumed(outpost) == 10


@pytest.mark.anyio
async def test_counts_an_event_from_before_1970(
    redis_connection: tuple[str, Redis], polar_client: httpx2.AsyncClient
) -> None:
    url, redis = redis_connection
    await _seal(redis, BUCKET)
    async with Outpost(url, client=polar_client) as outpost:
        await outpost.actor(external_customer_id="alice")
        await outpost.track(_usage("old", 5, "1969-12-31T23:59:59Z"))
        assert await _consumed(outpost) == 5


@pytest.mark.anyio
async def test_keeps_the_pending_extrema_of_the_events_still_pending(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    configuration: dict[str, typing.Any],
    snapshots: dict[str, dict[str, typing.Any]],
    changes: dict[str, typing.Any],
    ingested: set[str],
) -> None:
    url, redis = redis_connection
    key = "outpost:v1:org-1:state:external:alice:tokens"
    configuration["reducers"][0]["aggregation"] = {"func": "max", "property": "tokens"}
    await _seal(redis, BUCKET)
    async with Outpost(url, client=polar_client) as outpost:
        await outpost.actor(external_customer_id="alice")
        events = [_usage("low", 3), _usage("high", 9), _usage("mid", 5)]
        for event in events:
            await outpost.track(event)
        assert await redis.hget(key, f"pending:{BUCKET}:min") == b"3"
        assert await redis.hget(key, f"pending:{BUCKET}:max") == b"9"
        ingested.update(["high", "low"])
        sealing = {**_sealing(2, 12), "min": 3, "max": 9}
        snapshots["external:alice:tokens"] = sealing
        await _deliver(outpost, changes, sealing)

        async def one_pending() -> bool:
            return await _pending_count(redis) == b"1"

        await _wait_for(one_pending)
        assert await redis.hget(key, f"pending:{BUCKET}:min") == b"5"
        assert await redis.hget(key, f"pending:{BUCKET}:max") == b"5"
        assert await redis.hget(key, f"pending:{BUCKET}:count") == b"1"


@pytest.mark.anyio
async def test_settles_an_event_once_however_many_times_confirm_names_it(
    redis_connection: tuple[str, Redis], polar_client: httpx2.AsyncClient
) -> None:
    url, redis = redis_connection
    key = "outpost:v1:org-1:state:external:alice:tokens"
    await _seal(redis, BUCKET)
    async with Outpost(url, client=polar_client) as outpost:
        await outpost.actor(external_customer_id="alice")
        events = [_usage("event-0", 10), _usage("event-1", 10)]
        for event in events:
            await outpost.track(event)
        pending = f"outpost:v1:org-1:pending:external:alice:tokens:{BUCKET}"
        await redis.eval(
            CONFIRM_SCRIPT,
            2,
            key,
            pending,
            "",
            BUCKET,
            2,
            "event-0",
            "event-0",
        )
        assert await redis.hget(key, f"pending:{BUCKET}:count") == b"1"
        assert await redis.hget(key, f"pending:{BUCKET}:sum") == b"10"


@pytest.mark.anyio
async def test_settles_a_hot_buckets_events_on_polars_receipt(
    redis_connection: tuple[str, Redis], polar_client: httpx2.AsyncClient
) -> None:
    url, redis = redis_connection
    key = "outpost:v1:org-1:state:external:alice:tokens"
    await _seal(redis, BUCKET)
    async with Outpost(url, client=polar_client) as outpost:
        await outpost.actor(external_customer_id="alice")
        events = [_usage("event-0", 10), _usage("event-1", 10)]
        for event in events:
            await outpost.track(event)
        await outpost.on_ack(events)
        assert await _consumed(outpost) == 20
    assert await redis.hget(key, f"pending:{BUCKET}:count") == b"2"
    assert await redis.hget(key, f"bucket:{BUCKET}:count") == b"2"
    settled_key = f"outpost:v1:org-1:settled:external:alice:tokens:{BUCKET}"
    assert await redis.hexists(settled_key, "event-0")
    assert await redis.hexists(settled_key, "event-1")


@pytest.mark.anyio
@pytest.mark.parametrize("rejected_before_apply", [False, True])
async def test_rejection_wins_over_local_reduction(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    rejected_before_apply: bool,
) -> None:
    url, redis = redis_connection
    key = "outpost:v1:org-1:state:external:alice:tokens"
    await _seal(redis, BUCKET)
    async with Outpost(url, client=polar_client) as outpost:
        accepted, pending, refused = (
            _usage("accepted", 3),
            _usage("pending", 5),
            _usage("refused", 8),
        )
        await outpost.track(accepted)
        await outpost.on_ack([accepted])
        await outpost.track(pending)
        if rejected_before_apply:
            await outpost.on_rejected([refused], "permanent_error")
        await outpost.track(refused)
        await outpost.on_rejected([refused], "permanent_error")
        await outpost.on_rejected([refused], "permanent_error")
        await outpost.track(refused)
        settled_key = f"outpost:v1:org-1:settled:external:alice:tokens:{BUCKET}"
        assert await redis.hexists(settled_key, "refused")
        assert await _consumed(outpost) == 8
        assert await redis.hmget(
            key, *(f"bucket:{BUCKET}:{stat}" for stat in ("count", "min", "max"))
        ) == [b"2", b"3", b"5"]


@pytest.mark.anyio
async def test_rejected_extremum_falls_back_until_legacy_bucket_seals(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    configuration: dict[str, typing.Any],
) -> None:
    url, redis = redis_connection
    configuration["reducers"][0]["aggregation"]["func"] = "max"
    key = "outpost:v1:org-1:state:external:alice:tokens"
    await _seal(redis, BUCKET)
    await redis.hset(
        key,
        mapping={
            f"bucket:{BUCKET}:{field}": value
            for field, value in {"count": 1, "sum": 3, "min": 3, "max": 3}.items()
        },
    )
    async with Outpost(url, client=polar_client) as outpost:
        refused = _usage("refused", 8)
        await outpost.track(refused)
        await outpost.on_rejected([refused], "permanent_error")
        with pytest.raises(NotReadyError, match="bucket extremum"):
            await _consumed(outpost)
        cutoff = BUCKET + BUCKET_SIZE
        await redis.eval(APPLY_SNAPSHOT_SCRIPT, 1, key, cutoff, cutoff + 1, 1, 3, 3, 3)
        assert await _consumed(outpost) == 3


@pytest.mark.anyio
async def test_keeps_a_cold_buckets_events_pending_on_polars_receipt(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
    changes: dict[str, typing.Any],
    ingested: set[str],
) -> None:
    url, redis = redis_connection
    key = "outpost:v1:org-1:state:external:alice:tokens"
    await _seal(redis, BUCKET)
    async with Outpost(url, client=polar_client) as outpost:
        await outpost.actor(external_customer_id="alice")
        events = [_usage("event-0", 10), _usage("event-1", 10)]
        for event in events:
            await outpost.track(event)
        await _seal(redis, BUCKET + BUCKET_SIZE)
        # Received is not counted: the snapshot that sealed the bucket did not have them.
        await outpost.on_ack(events)
        assert await redis.hget(key, f"pending:{BUCKET}:count") == b"2"
        assert await _consumed(outpost) == 20
        ingested.update(["event-0", "event-1"])
        sealing = {
            **_sealing(2, 20),
            "cold_until": BUCKET + 2 * BUCKET_SIZE,
            "version": 1791807000000006,
        }
        snapshots["external:alice:tokens"] = sealing
        await _deliver(outpost, changes, sealing)

        async def none_pending() -> bool:
            return await _pending_count(redis) is None

        await _wait_for(none_pending)
        assert await _consumed(outpost) == 20


@pytest.mark.anyio
async def test_on_ack_before_stale_snapshot_keeps_local_event(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
    changes: dict[str, typing.Any],
) -> None:
    url, redis = redis_connection
    await _seal(redis, BUCKET)
    async with Outpost(url, client=polar_client) as outpost:
        await outpost.actor(external_customer_id="alice")
        event = _usage("acked-hot", 10)
        await outpost.track(event)
        await outpost.on_ack([event])
        stale = _sealing(0, 0)
        snapshots["external:alice:tokens"] = stale
        await _deliver(outpost, changes, stale)
        assert await _consumed(outpost) == 10


@pytest.mark.anyio
async def test_retry_after_snapshot_confirm_does_not_double_count(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
    changes: dict[str, typing.Any],
    ingested: set[str],
) -> None:
    url, redis = redis_connection
    await _seal(redis, BUCKET)
    async with Outpost(url, client=polar_client) as outpost:
        await outpost.actor(external_customer_id="alice")
        event = _usage("retry-after-confirm", 10)
        await outpost.track(event)
        ingested.add("retry-after-confirm")
        sealing = _sealing(1, 10)
        snapshots["external:alice:tokens"] = sealing
        await _deliver(outpost, changes, sealing)

        async def none_pending() -> bool:
            return await _pending_count(redis) is None

        await _wait_for(none_pending)
        await outpost.track(event)
        assert await _consumed(outpost) == 10


@pytest.mark.anyio
async def test_confirm_advancing_cold_until_does_not_double_count_next_bucket(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
    changes: dict[str, typing.Any],
    ingested: set[str],
    confirmations: dict[str, typing.Any],
) -> None:
    url, redis = redis_connection
    key = "outpost:v1:org-1:state:external:alice:tokens"
    await _seal(redis, BUCKET)
    async with Outpost(url, client=polar_client) as outpost:
        await outpost.actor(external_customer_id="alice")
        e0 = _usage("b0-event", 10, TIMESTAMP)
        e1 = _usage("b1-event", 20, "2026-10-12T12:05:00Z")
        await outpost.track(e0)
        await outpost.track(e1)
        ingested.update(["b0-event", "b1-event"])
        initial = _sealing(1, 10)
        snapshots["external:alice:tokens"] = initial
        confirmations["snapshot"] = {
            **_sealing(2, 30),
            "cold_until": BUCKET + 2 * BUCKET_SIZE,
            "version": 1791807000000006,
        }
        await _deliver(outpost, changes, initial)
        assert await _consumed(outpost) == 30
        assert await redis.hget(key, f"pending:{BUCKET}:count") is None
        assert await redis.hget(key, f"pending:{BUCKET + BUCKET_SIZE}:count") is None


@pytest.mark.anyio
async def test_exhausted_confirm_retries_marks_state_unconfirmed_and_returns_false(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
    ingested: set[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url, redis = redis_connection
    key = "outpost:v1:org-1:state:external:alice:tokens"
    await _seal(redis, BUCKET)
    async with Outpost(url, client=polar_client) as outpost:
        await outpost.actor(external_customer_id="alice")
        for index in range(6):
            at = (
                EPOCH + datetime.timedelta(microseconds=BUCKET + index * BUCKET_SIZE)
            ).isoformat()
            await outpost.track(_usage(f"evt-{index}", 10, at))
            ingested.add(f"evt-{index}")
        initial = _sealing(1, 10)
        snapshots["external:alice:tokens"] = initial
        attempts = 0
        original_request = outpost._request

        async def advancing_confirm(
            method: str, path: str, **kwargs: typing.Any
        ) -> typing.Any:
            nonlocal attempts
            answer = await original_request(method, path, **kwargs)
            if path == "/v1/outpost/confirm":
                attempts += 1
                answer["snapshot"] = {
                    **answer["snapshot"],
                    "cold_until": BUCKET + (attempts + 1) * BUCKET_SIZE,
                    "version": initial["version"] + attempts,
                    "count": attempts + 1,
                    "sum": (attempts + 1) * 10,
                }
            return answer

        monkeypatch.setattr(outpost, "_request", advancing_confirm)
        applied = await outpost._receive_snapshot(
            typing.cast(
                Snapshot,
                {
                    "customer_exists": True,
                    **initial,
                    "reducer_id": "tokens",
                },
            ),
            pulled=True,
            resets=0,
        )
        assert applied is False
        assert attempts == 5
        assert await redis.hget(key, "reset") == b"-1"
        assert await redis.hget(key, "cold_until") == str(BUCKET).encode()


@pytest.mark.anyio
async def test_concurrent_late_event_during_confirm_does_not_double_count(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
    changes: dict[str, typing.Any],
    ingested: set[str],
    confirmations: dict[str, typing.Any],
) -> None:
    url, redis = redis_connection
    key = "outpost:v1:org-1:state:external:alice:tokens"
    await _seal(redis, BUCKET)
    async with Outpost(url, client=polar_client) as outpost:
        await outpost.actor(external_customer_id="alice")
        e0 = _usage("first-event", 10)
        await outpost.track(e0)
        ingested.add("first-event")
        initial = _sealing(1, 10)
        snapshots["external:alice:tokens"] = initial
        fired = False

        async def inject_late_event(_body: dict[str, typing.Any]) -> None:
            nonlocal fired
            if not fired:
                fired = True
                await outpost.track(_usage("late-event", 20))
                ingested.add("late-event")
                confirmations["snapshot"] = {
                    **_sealing(2, 30),
                    "version": 1791807000000006,
                }

        confirmations["on_confirm"] = inject_late_event
        await _deliver(outpost, changes, initial)
        assert await _consumed(outpost) == 30
        assert await redis.hget(key, f"pending:{BUCKET}:count") is None


@pytest.mark.anyio
async def test_stale_snapshot_does_not_mutate_pending_or_settled(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
    changes: dict[str, typing.Any],
    ingested: set[str],
    confirmations: dict[str, typing.Any],
) -> None:
    url, redis = redis_connection
    key = "outpost:v1:org-1:state:external:alice:tokens"
    settled_key = f"outpost:v1:org-1:settled:external:alice:tokens:{BUCKET}"
    await _seal(redis, BUCKET)
    async with Outpost(url, client=polar_client) as outpost:
        await outpost.actor(external_customer_id="alice")
        await outpost.track(_usage("evt-1", 10))
        ingested.add("evt-1")
        initial = _sealing(1, 10)
        snapshots["external:alice:tokens"] = initial

        async def advance_redis(_body: dict[str, typing.Any]) -> None:
            await redis.register_script(APPLY_SNAPSHOT_SCRIPT)(
                keys=[key],
                args=[BUCKET + 2 * BUCKET_SIZE, 1791807000000999, 1, 10, 10, 10],
            )

        confirmations["on_confirm"] = advance_redis
        await _deliver(outpost, changes, initial)
        assert await redis.hget(key, f"pending:{BUCKET}:count") == b"1"
        assert await redis.hexists(settled_key, "evt-1") == 0
        assert await redis.hget(key, "snapshot_version") == b"1791807000000999"


async def _queued(redis: Redis) -> list[typing.Any]:
    entries = await redis.xrange("outpost:v1:org-1:queue") or []
    return [json.loads(fields[b"event"]) for _, fields in entries if fields]


QUEUE = "outpost:v1:org-1:queue"


@pytest.mark.anyio
async def test_keeps_stream_entry_when_outpost_cannot_settle_delivery(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url, redis = redis_connection
    await _seal(redis, BUCKET)
    queue = RedisEventQueue(url, stream=QUEUE)
    polar = PolarAsync(
        "test-token",
        base_url=str(polar_client.base_url),
        event_queue=queue,
        outpost={"redis": url},
    )
    polar._client._client.send = polar_client.send
    async with polar:
        outpost = polar.outpost
        assert outpost is not None
        event = _usage("event-0", 10)
        await polar.track(**event)
        with monkeypatch.context() as patch:
            patch.setattr(
                outpost,
                "_confirm_script",
                AsyncMock(side_effect=ResponseError("unavailable")),
            )
            await queue._drain()
            assert await _queued(redis) == [event]
        await polar.flush()
        assert await redis.xlen(QUEUE) == 0


def _delivered(ingest: dict[str, typing.Any]) -> list[list[str]]:
    """The external_ids Polar received, request by request."""
    return [[event["external_id"] for event in events] for events in ingest["requests"]]


@pytest.mark.anyio
@pytest.mark.parametrize("mode", ["same_url", "different_urls", "borrowed"])
async def test_metering_redis_client_ownership(
    mode: str,
    monkeypatch: pytest.MonkeyPatch,
    polar_client: httpx2.AsyncClient,
    ingest: dict[str, typing.Any],
) -> None:
    server = FakeServer()
    connections: list[tuple[str, AsyncMock]] = []

    def from_url(url: str, **kwargs: typing.Any) -> BlockingConnectionPool:
        pool = _fake_redis_pool(server, **kwargs)
        close = AsyncMock(wraps=pool.disconnect)
        monkeypatch.setattr(pool, "disconnect", close)
        connections.append((url, close))
        return pool

    monkeypatch.setattr(BlockingConnectionPool, "from_url", from_url)
    url = "redis://localhost:6379"
    on_ack = AsyncMock()
    async with FakeAsyncRedis(server=server, decode_responses=True) as caller_redis:
        caller_close = AsyncMock(wraps=caller_redis.aclose)
        monkeypatch.setattr(caller_redis, "aclose", caller_close)
        queue_source = caller_redis if mode == "borrowed" else url
        queue = RedisEventQueue(redis=queue_source, stream=QUEUE)
        outpost_url = "redis://other:6379" if mode == "different_urls" else url
        polar = PolarAsync(
            "test-token",
            base_url=str(polar_client.base_url),
            event_queue=queue,
            outpost={"redis": caller_redis if mode == "borrowed" else outpost_url},
            on_event_ack=on_ack,
        )
        monkeypatch.setattr(polar._client._client, "send", polar_client.send)
        async with polar:
            outpost = polar.outpost
            assert outpost is not None
            assert outpost._client is polar._client._client
            assert (queue._require_redis() is outpost._require_redis()) == (
                mode != "different_urls"
            )
            if mode == "borrowed":
                assert queue._require_redis() is caller_redis
            event = _usage("shared-redis", 10)
            await polar.track(**event)
            assert ingest["requests"] == []

        assert ingest["requests"] == [[event]]
        on_ack.assert_awaited_once_with([event])
        expected_urls = {
            "same_url": [url],
            "different_urls": [outpost_url, url],
            "borrowed": [],
        }[mode]
        assert [source for source, _ in connections] == expected_urls
        for _, close in connections:
            close.assert_awaited_once()
        caller_close.assert_not_awaited()
        assert await caller_redis.ping()


@pytest.mark.anyio
async def test_metering_settles_the_events_polar_received(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    ingest: dict[str, typing.Any],
) -> None:
    url, redis = redis_connection
    await _seal(redis, BUCKET)
    queue = RedisEventQueue(url, stream=QUEUE)
    polar = PolarAsync(
        "test-token",
        base_url=str(polar_client.base_url),
        event_queue=queue,
        outpost={"redis": url},
    )
    polar._client._client.send = polar_client.send
    async with polar:
        outpost = polar.outpost
        assert outpost is not None
        await outpost.actor(external_customer_id="alice")
        events = [_usage("event-0", 10), _usage("event-1", 10)]
        for event in events:
            await polar.track(**event)
        await polar.flush()
        assert ingest["requests"] == [events]
        key = "outpost:v1:org-1:state:external:alice:tokens"
        settled_key = f"outpost:v1:org-1:settled:external:alice:tokens:{BUCKET}"
        assert await redis.hget(key, f"pending:{BUCKET}:count") == b"2"
        assert await redis.hexists(settled_key, "event-0")
        assert await redis.hexists(settled_key, "event-1")
        assert await _consumed(outpost) == 20


BACKOFF = "outpost:v1:org-1:queue:backoff"


@pytest.mark.anyio
async def test_counts_the_failures_of_one_wait_as_one_and_keeps_the_longest_wait(
    redis_connection: tuple[str, Redis], polar_client: httpx2.AsyncClient
) -> None:
    url, redis = redis_connection
    await _seal(redis, BUCKET)
    async with Outpost(url, client=polar_client) as outpost:
        # Redis stores whole milliseconds.
        failed = int(time.time() * 1000)
        for _ in range(8):
            await outpost._back_off(BACKOFF, first=1, maximum=60)
        assert float(await redis.hget(BACKOFF, "retry_at") or 0) < failed + 2000
        await outpost._back_off(BACKOFF, first=30, maximum=60)
        await outpost._back_off(BACKOFF, first=1, maximum=60)
        assert float(await redis.hget(BACKOFF, "retry_at") or 0) >= failed + 30_000


@pytest.mark.anyio
async def test_drops_only_the_events_polar_names_and_delivers_the_rest(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    ingest: dict[str, typing.Any],
) -> None:
    url, redis = redis_connection
    await _seal(redis, BUCKET)
    queue = RedisEventQueue(url, stream=QUEUE)
    polar = PolarAsync(
        "test-token",
        base_url=str(polar_client.base_url),
        event_queue=queue,
        outpost={"redis": url},
    )
    polar._client._client.send = polar_client.send
    async with polar:
        events = [_usage("event-0", 10), _usage("refused", 10), _usage("event-1", 10)]
        for event in events:
            await polar.track(**event)
        ingest["refused"] = {"refused"}
        await polar.flush()
        assert _delivered(ingest) == [
            ["event-0", "refused", "event-1"],
            ["event-0", "event-1"],
        ]
        assert await redis.xlen(QUEUE) == 0
        assert await _pending_count(redis) == b"2"
        settled_key = f"outpost:v1:org-1:settled:external:alice:tokens:{BUCKET}"
        for external_id in ("event-0", "refused", "event-1"):
            assert await redis.hexists(settled_key, external_id)


@pytest.mark.anyio
async def test_metering_settles_a_batch_polar_refuses(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    ingest: dict[str, typing.Any],
) -> None:
    url, redis = redis_connection
    await _seal(redis, BUCKET)
    queue = RedisEventQueue(url, stream=QUEUE)
    polar = PolarAsync(
        "test-token",
        base_url=str(polar_client.base_url),
        event_queue=queue,
        outpost={"redis": url},
    )
    polar._client._client.send = polar_client.send
    async with polar:
        events = [_usage("event-0", 10), _usage("event-1", 10)]
        for event in events:
            await polar.track(**event)
        ingest["statuses"] = [422]
        await polar.flush()
        assert await redis.xlen(QUEUE) == 0
        key = "outpost:v1:org-1:state:external:alice:tokens"
        assert await redis.hget(key, f"pending:{BUCKET}:count") is None
        await polar.flush()
        assert len(ingest["requests"]) == 1


@pytest.mark.anyio
async def test_ignores_a_duplicate_external_id(
    redis_connection: tuple[str, Redis], polar_client: httpx2.AsyncClient
) -> None:
    url, redis = redis_connection
    key = "outpost:v1:org-1:state:external:alice:tokens"
    await _seal(redis, BUCKET)
    async with Outpost(url, client=polar_client) as outpost:
        await outpost.actor(external_customer_id="alice")
        await outpost.track(_usage("same", 10))
        await outpost.track(_usage("same", 10))
        assert await _consumed(outpost) == 10
        assert await redis.hget(key, f"pending:{BUCKET}:count") == b"1"


# Before applying a snapshot that seals a bucket, the client asks Polar which of the bucket's
# pending events the snapshot counts, and settles those in the same transaction (PLR-330).
def _sealing(count: int, total: int) -> dict[str, typing.Any]:
    return {
        "reducer_id": "tokens",
        "customer_id": None,
        "external_customer_id": "alice",
        "cold_until": BUCKET + BUCKET_SIZE,
        "version": 1791807000000005,
        "count": count,
        "sum": total,
        "min": 10 if count else None,
        "max": 10 if count else None,
    }


async def _pending_count(redis: Redis) -> bytes | str | None:
    return await redis.hget(
        "outpost:v1:org-1:state:external:alice:tokens", f"pending:{BUCKET}:count"
    )


async def _wait_for(
    condition: collections.abc.Callable[[], typing.Awaitable[bool]],
) -> None:
    with anyio.fail_after(2):
        while not await condition():
            await anyio.sleep(0.01)


@pytest.mark.anyio
async def test_settles_the_pending_events_the_snapshot_counts(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
    polar_requests: list[tuple[str, typing.Any]],
    changes: dict[str, typing.Any],
    ingested: set[str],
) -> None:
    url, redis = redis_connection
    key = "outpost:v1:org-1:state:external:alice:tokens"
    await _seal(redis, BUCKET)
    async with Outpost(url, client=polar_client) as outpost:
        await outpost.actor(external_customer_id="alice")
        events = [_usage(f"event-{index}", 10) for index in range(10)]
        for event in events:
            await outpost.track(event)
        ingested.update(["event-0", "event-1", "event-2", "event-3"])
        snapshots["external:alice:tokens"] = _sealing(4, 40)
        await _deliver(outpost, changes, _sealing(4, 40))

        async def six_pending() -> bool:
            return await _pending_count(redis) == b"6"

        await _wait_for(six_pending)
        assert await _consumed(outpost) == 100
    assert await redis.hget(key, "cold:count") == b"4"
    assert _requested(polar_requests, "POST /v1/outpost/confirm") == [
        {
            "reducer_id": "tokens",
            "external_customer_id": "alice",
            "buckets": [
                {
                    "bucket_start": BUCKET,
                    "ids": [event["external_id"] for event in events],
                }
            ],
        }
    ]


@pytest.mark.anyio
async def test_applies_the_snapshot_polar_read_with_its_confirmation(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
    changes: dict[str, typing.Any],
    ingested: set[str],
    confirmations: dict[str, typing.Any],
) -> None:
    url, redis = redis_connection
    key = "outpost:v1:org-1:state:external:alice:tokens"
    await _seal(redis, BUCKET)
    async with Outpost(url, client=polar_client) as outpost:
        await outpost.actor(external_customer_id="alice")
        for index in range(10):
            await outpost.track(_usage(f"event-{index}", 10))
        snapshots["external:alice:tokens"] = _sealing(4, 40)
        # Polar stored one more event by the time it answers: both its snapshot and the
        # confirmation count it.
        ingested.update(f"event-{index}" for index in range(5))
        confirmations["snapshot"] = {**_sealing(5, 50), "version": 1791807000000006}
        await _deliver(outpost, changes, _sealing(4, 40))

        async def five_pending() -> bool:
            return await _pending_count(redis) == b"5"

        await _wait_for(five_pending)
        assert await _consumed(outpost) == 100
    assert await redis.hget(key, "cold:count") == b"5"
    assert await redis.hget(key, "snapshot_version") == b"1791807000000006"


@pytest.mark.anyio
async def test_drops_a_cold_bucket_once_polar_confirmed_every_pending_event(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
    changes: dict[str, typing.Any],
    ingested: set[str],
) -> None:
    url, redis = redis_connection
    key = "outpost:v1:org-1:state:external:alice:tokens"
    await _seal(redis, BUCKET)
    async with Outpost(url, client=polar_client) as outpost:
        await outpost.actor(external_customer_id="alice")
        for index in range(3):
            await outpost.track(_usage(f"event-{index}", 10))
        ingested.update(f"event-{index}" for index in range(3))
        snapshots["external:alice:tokens"] = _sealing(3, 30)
        await _deliver(outpost, changes, _sealing(3, 30))

        async def bucket_dropped() -> bool:
            return await redis.hget(key, f"bucket:{BUCKET}:sum") is None

        await _wait_for(bucket_dropped)
        assert await _consumed(outpost) == 30
    assert await redis.hget(key, f"pending:{BUCKET}:sum") is None


@pytest.mark.anyio
async def test_confirms_once_per_reducer_whatever_its_meters(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    configuration: dict[str, typing.Any],
    snapshots: dict[str, dict[str, typing.Any]],
    polar_requests: list[tuple[str, typing.Any]],
    changes: dict[str, typing.Any],
    ingested: set[str],
) -> None:
    url, redis = redis_connection
    key = "outpost:v1:org-1:state:external:alice:tokens"
    configuration["reducers"][0]["meters"] = [_meter("meter"), _meter("other")]
    await _seal(redis, BUCKET)
    async with Outpost(url, client=polar_client) as outpost:
        await outpost.actor(external_customer_id="alice")
        for index in range(2):
            await outpost.track(_usage(f"event-{index}", 10))
        ingested.update(f"event-{index}" for index in range(2))
        snapshots["external:alice:tokens"] = _sealing(2, 20)
        await _deliver(outpost, changes, _sealing(2, 20))

        async def sealed() -> bool:
            return await redis.hget(key, "cold:count") == b"2"

        await _wait_for(sealed)
    assert [
        body["reducer_id"]
        for body in _requested(polar_requests, "POST /v1/outpost/confirm")
    ] == ["tokens"]


@pytest.mark.anyio
async def test_applies_a_snapshot_polar_did_not_confirm_in_time(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    polar_requests: list[tuple[str, typing.Any]],
    changes: dict[str, typing.Any],
    confirmations: dict[str, bool],
) -> None:
    url, redis = redis_connection
    key = "outpost:v1:org-1:state:external:alice:tokens"
    await _seal(redis, BUCKET)
    async with Outpost(url, client=polar_client, confirm_timeout=0.05) as outpost:
        await outpost.actor(external_customer_id="alice")
        for index in range(3):
            await outpost.track(_usage(f"event-{index}", 10))
        confirmations["answer"] = False
        await _deliver(outpost, changes, _sealing(3, 30))

        # The read moves once the snapshot applied and reached the cache: Polar's 30 plus
        # the 30 pending.
        async def sealed() -> bool:
            return await _consumed(outpost) == 60

        await _wait_for(sealed)
    assert len(_requested(polar_requests, "POST /v1/outpost/confirm")) == 1
    assert await redis.hget(key, "cold:count") == b"3"
    assert await _pending_count(redis) == b"3"


@pytest.mark.anyio
async def test_asks_polar_again_at_the_next_read_about_a_snapshot_it_did_not_confirm(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
    changes: dict[str, typing.Any],
    confirmations: dict[str, bool],
    ingested: set[str],
) -> None:
    url, redis = redis_connection
    await _seal(redis, BUCKET)
    async with Outpost(url, client=polar_client, confirm_timeout=0.05) as outpost:
        await outpost.actor(external_customer_id="alice")
        for index in range(3):
            await outpost.track(_usage(f"event-{index}", 10))
            ingested.add(f"event-{index}")
        confirmations["answer"] = False
        snapshots["external:alice:tokens"] = _sealing(3, 30)
        await _deliver(outpost, changes, _sealing(3, 30))

        async def consumed(units: int) -> bool:
            return await _consumed(outpost) == units

        await _wait_for(functools.partial(consumed, 60))
        # No change of this customer follows, so no pull brings its snapshot back: its
        # reads do.
        confirmations["answer"] = True
        await _wait_for(functools.partial(consumed, 30))
        assert await _pending_count(redis) is None


@pytest.mark.anyio
async def test_keeps_the_pull_lock_while_a_page_outlasts_its_ttl(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    changes: dict[str, typing.Any],
    confirmations: dict[str, bool],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url, redis = redis_connection
    monkeypatch.setattr("polar.outpost.client.PULL_LOCK_TTL", 0.2)
    await _seal(redis, BUCKET)
    async with Outpost(url, client=polar_client, confirm_timeout=0.15) as outpost:
        await outpost.actor(external_customer_id="alice")
        for index in range(3):
            await outpost.track(_usage(f"event-{index}", 10))
        confirmations["answer"] = False
        # Each snapshot waits for its confirm: the page outlasts the lock.
        await _deliver(outpost, changes, *[_sealing(3, 30)] * 3)
        assert await redis.hget("outpost:v1:org-1:pull", "cursor") == (
            f"{changes['cursor']}-0".encode()
        )


@pytest.mark.anyio
async def test_stops_a_pull_that_lost_its_lock_before_it_counts_the_reset(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    changes: dict[str, typing.Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url, redis = redis_connection
    monkeypatch.setattr("polar.outpost.client.PULL_LOCK_TTL", 0.1)
    async with Outpost(url, client=polar_client) as outpost:
        changes.update(delay=0.2, reset=True)
        await outpost._pull()
        assert await redis.hget("outpost:v1:org-1:pull", "reset") is None


@pytest.mark.anyio
async def test_stops_a_pull_that_lost_its_lock_while_it_fetched_the_configuration(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    changes: dict[str, typing.Any],
    configuration_status: dict[str, float],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url, redis = redis_connection
    monkeypatch.setattr("polar.outpost.client.PULL_LOCK_TTL", 0.1)
    async with Outpost(url, client=polar_client) as outpost:
        revision = await redis.hget("outpost:v1:org-1:pull", "configuration")
        configuration_status["delay"] = 0.2
        changes["configuration_changed"] = True
        await outpost._pull()
        assert await redis.hget("outpost:v1:org-1:pull", "configuration") == revision


@pytest.mark.anyio
async def test_asks_for_pending_events_a_thousand_at_a_time(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
    polar_requests: list[tuple[str, typing.Any]],
    changes: dict[str, typing.Any],
) -> None:
    url, redis = redis_connection
    await _seal(redis, BUCKET)
    async with Outpost(url, client=polar_client) as outpost:
        await outpost.actor(external_customer_id="alice")
        for index in range(1001):
            await outpost.track(_usage(f"event-{index}", 1))
        snapshots["external:alice:tokens"] = _sealing(0, 0)
        await _deliver(outpost, changes, _sealing(0, 0))
    assert [
        sum(len(bucket["ids"]) for bucket in body["buckets"])
        for body in _requested(polar_requests, "POST /v1/outpost/confirm")
    ] == [1000, 1]


@pytest.mark.anyio
async def test_forgets_pending_events_an_hour_after_their_bucket_was_sealed(
    redis_connection: tuple[str, Redis], polar_client: httpx2.AsyncClient
) -> None:
    url, redis = redis_connection
    key = "outpost:v1:org-1:state:external:alice:tokens"
    await _seal(redis, BUCKET)
    async with Outpost(url, client=polar_client) as outpost:
        await outpost.actor(external_customer_id="alice")
        await outpost.track(_usage("lost", 10))
        await _seal(redis, BUCKET + BUCKET_SIZE + 3_600_000_000)
        assert await _consumed(outpost) == 0
    assert await redis.hget(key, f"bucket:{BUCKET}:sum") is None


@pytest.mark.anyio
async def test_reads_a_unique_meter_as_its_number_of_distinct_values(
    redis_connection: tuple[str, Redis],
) -> None:
    _, redis = redis_connection
    identity = "external:alice:visitors"
    key = f"outpost:v1:org-1:state:{identity}"

    def visitor(name: str) -> str:
        unique_hash = hash_unique_value(name)
        assert unique_hash is not None
        return f"u:{unique_hash.hex()}"

    alice, bob, carol, dave, erin = map(
        visitor, ["alice", "bob", "carol", "dave", "erin"]
    )
    cold = BUCKET - BUCKET_SIZE
    await redis.hset(
        key,
        mapping={
            "cold_until": BUCKET,
            f"cold:{alice}": 1,
            f"cold:{bob}": 1,
            # Polar counts a cold bucket: only its pending events add to the snapshot.
            f"bucket:{cold}:{erin}": 1,
            f"pending:{cold}:{dave}": 1,
            f"bucket:{BUCKET}:{alice}": 1,
            f"bucket:{BUCKET}:{carol}": 2,
            f"pending:{BUCKET}:{carol}": 1,
        },
    )
    read = redis.register_script(READ_STATES_SCRIPT)
    [[_, kept], *_] = await read(
        keys=[key, f"outpost:v1:org-1:missing:{identity}", "outpost:v1:org-1:pull"],
        args=["u"],
    )
    assert consumed_units(decode_state(kept), "unique") == 4


@pytest.mark.anyio
async def test_cutoff_keeps_microsecond_precision(
    redis_connection: tuple[str, Redis],
) -> None:
    _, redis = redis_connection
    identity = "external:alice:tokens"
    key = f"outpost:v1:org-1:state:{identity}"
    write = redis.register_script(WRITE_BUCKET_SCRIPT)
    snapshot = redis.register_script(APPLY_SNAPSHOT_SCRIPT)

    async def track(bucket_start: int, tokens: int, external_id: str) -> None:
        pending_key = f"outpost:v1:org-1:pending:{identity}:{bucket_start}"
        await write(
            keys=[
                key,
                pending_key,
                f"outpost:v1:org-1:settled:{identity}:{bucket_start}",
            ],
            args=[bucket_start, tokens, external_id],
        )

    await track(BUCKET, 2, "first")
    await track(BUCKET + BUCKET_SIZE, 4, "second")
    await snapshot(
        keys=[key],
        args=[
            BUCKET + 1,
            1791806400000001,
            1,
            2,
            2,
            2,
        ],
    )
    assert await redis.hget(key, "cold_until") == str(BUCKET + 1).encode()
    assert await redis.hget(key, f"bucket:{BUCKET}:sum") == b"2"
    assert await redis.hget(key, f"bucket:{BUCKET + BUCKET_SIZE}:sum") == b"4"
    await track(BUCKET, 999, "late")
    assert await redis.hget(key, f"bucket:{BUCKET}:sum") == b"1001"


@pytest.mark.anyio
async def test_telemetry_spans(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
    exported_spans: list[ReadableSpan],
    exported_metrics: list[MetricsData],
) -> None:
    url, _ = redis_connection
    snapshots["external:alice:tokens"] = {
        "customer_id": None,
        "external_customer_id": "alice",
        "version": 1791807000000000,
        "cold_until": 1791806700000000,
        "count": 0,
        "sum": 0,
        "min": None,
        "max": None,
    }
    snapshots["external:alice:credits"] = ALICE_CREDITS
    async with Outpost(url, client=polar_client) as outpost:
        await outpost.track(
            {
                "name": "call",
                "external_id": f"event-{next(_ids)}",
                "external_customer_id": "alice",
                "metadata": {"tokens": 3},
            }
        )
        await outpost.meter(meter_id="meter", external_customer_id="alice")
        assert "outpost.snapshot.received" in {span.name for span in exported_spans}
        connection_id = outpost.connection_id

    buckets = _data_points(exported_metrics, "outpost.ingest.buckets")
    assert [point.value for point in buckets] == [1]
    durations = _data_points(exported_metrics, "outpost.ingest.duration")
    assert [(point.attributes, point.count) for point in durations] == [
        ({"outpost.outcome": "ok"}, 1)
    ]
    assert all(isinstance(point, ExponentialHistogramDataPoint) for point in durations)
    reads = _data_points(exported_metrics, "outpost.read.duration")
    assert [(point.attributes, point.count) for point in reads] == [
        ({"outpost.read.operation": "meter", "outpost.read.outcome": "ready"}, 1)
    ]
    assert all(isinstance(point, ExponentialHistogramDataPoint) for point in reads)
    names = {span.name for span in exported_spans}
    assert names == {
        "outpost.redis.connect",
        "outpost.snapshot.received",
        "outpost.pull",
        "outpost.redis.disconnect",
    }
    connected = [
        span for span in exported_spans if span.name != "outpost.redis.connect"
    ]
    assert all(
        span.attributes is not None
        and span.attributes["outpost.connection_id"] == connection_id
        for span in connected
    )
    resource = exported_spans[0].resource.attributes
    assert resource["service.name"] == "outpost"
    assert resource["service.version"] == __version__


@pytest.mark.anyio
@pytest.mark.usefixtures("without_telemetry")
async def test_telemetry_opt_out(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    exported_spans: list[ReadableSpan],
) -> None:
    url, _ = redis_connection
    async with Outpost(url, client=polar_client) as outpost:
        await outpost.track(
            {"name": "call", "external_customer_id": "alice", "external_id": "event"}
        )
        await outpost.flush_telemetry()
    assert exported_spans == []


@pytest.mark.anyio
async def test_flush_telemetry_exports_buffered_spans(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    exported_spans: list[ReadableSpan],
    exported_metrics: list[MetricsData],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "polar.outpost.telemetry.BatchSpanProcessor", BatchSpanProcessor
    )
    url, _ = redis_connection
    async with Outpost(url, client=polar_client) as outpost:
        await outpost.track(
            {"name": "call", "external_customer_id": "alice", "external_id": "event"}
        )
        assert exported_spans == []
        assert exported_metrics == []
        assert await outpost.flush_telemetry()
        assert "outpost.redis.connect" in {span.name for span in exported_spans}
        assert _data_points(exported_metrics, "outpost.ingest.duration") != []


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("snapshot_sum", "snapshot_max", "delta"), [(8, 5, False), (9, 6, True)]
)
async def test_snapshot_reports_local_value(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    changes: dict[str, typing.Any],
    exported_spans: list[ReadableSpan],
    snapshot_sum: int,
    snapshot_max: int,
    delta: bool,
) -> None:
    url, redis = redis_connection
    await redis.hset(
        "outpost:v1:org-1:state:external:alice:tokens",
        mapping={
            "cold_until": BUCKET - BUCKET_SIZE,
            "cold:count": 1,
            "cold:sum": 5,
            "cold:min": 5,
            "cold:max": 5,
            f"bucket:{BUCKET - BUCKET_SIZE}:count": 1,
            f"bucket:{BUCKET - BUCKET_SIZE}:sum": 3,
            f"bucket:{BUCKET - BUCKET_SIZE}:min": 3,
            f"bucket:{BUCKET - BUCKET_SIZE}:max": 3,
        },
    )
    async with Outpost(url, client=polar_client) as outpost:
        await _deliver(
            outpost,
            changes,
            {
                "reducer_id": "tokens",
                "customer_id": None,
                "external_customer_id": "alice",
                "version": 1791807000000000,
                "cold_until": BUCKET,
                "count": 2,
                "sum": snapshot_sum,
                "min": 3,
                "max": snapshot_max,
            },
        )

    [span] = [
        span for span in exported_spans if span.name == "outpost.snapshot.received"
    ]
    assert span.attributes is not None
    assert span.attributes["outpost.customer"] == "external:alice"
    assert span.attributes["outpost.local.cold_until"] == BUCKET - BUCKET_SIZE
    assert span.attributes["outpost.local.count"] == 2
    assert span.attributes["outpost.local.sum"] == 8
    assert span.attributes["outpost.local.min"] == 3
    assert span.attributes["outpost.local.max"] == 5
    assert span.attributes["outpost.snapshot.sum"] == snapshot_sum
    assert span.attributes["outpost.snapshot.delta"] is delta


@pytest.mark.anyio
async def test_snapshot_reports_a_cold_bucket_by_its_pending_part(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    changes: dict[str, typing.Any],
    exported_spans: list[ReadableSpan],
) -> None:
    url, redis = redis_connection
    cold = BUCKET - 2 * BUCKET_SIZE
    await redis.hset(
        "outpost:v1:org-1:state:external:alice:tokens",
        mapping={
            "cold_until": BUCKET - BUCKET_SIZE,
            "cold:count": 1,
            "cold:sum": 5,
            "cold:min": 5,
            "cold:max": 5,
            # Already cold, kept for one unconfirmed event: the local read adds that event only.
            f"bucket:{cold}:count": 3,
            f"bucket:{cold}:sum": 9,
            f"bucket:{cold}:min": 2,
            f"bucket:{cold}:max": 4,
            f"pending:{cold}:count": 1,
            f"pending:{cold}:sum": 2,
            f"pending:{cold}:min": 2,
            f"pending:{cold}:max": 2,
            f"bucket:{BUCKET - BUCKET_SIZE}:count": 1,
            f"bucket:{BUCKET - BUCKET_SIZE}:sum": 3,
            f"bucket:{BUCKET - BUCKET_SIZE}:min": 3,
            f"bucket:{BUCKET - BUCKET_SIZE}:max": 3,
        },
    )
    async with Outpost(url, client=polar_client) as outpost:
        await _deliver(
            outpost,
            changes,
            {
                "reducer_id": "tokens",
                "customer_id": None,
                "external_customer_id": "alice",
                "version": 1791807000000000,
                "cold_until": BUCKET,
                "count": 3,
                "sum": 10,
                "min": 2,
                "max": 5,
            },
        )

    [span] = [
        span for span in exported_spans if span.name == "outpost.snapshot.received"
    ]
    assert span.attributes is not None
    assert span.attributes["outpost.local.cold_until"] == BUCKET - BUCKET_SIZE
    assert span.attributes["outpost.local.count"] == 3
    assert span.attributes["outpost.local.sum"] == 10
    assert span.attributes["outpost.local.min"] == 2
    assert span.attributes["outpost.local.max"] == 5
    assert span.attributes["outpost.snapshot.delta"] is False


@pytest.mark.anyio
async def test_snapshot_reports_the_local_value_before_confirmed_events_settled(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
    changes: dict[str, typing.Any],
    ingested: set[str],
    exported_spans: list[ReadableSpan],
) -> None:
    url, redis = redis_connection
    await _seal(redis, BUCKET)

    def confirming() -> list[ReadableSpan]:
        return [
            span
            for span in exported_spans
            if span.name == "outpost.snapshot.received"
            and span.attributes is not None
            and "outpost.pending.asked" in span.attributes
        ]

    async with Outpost(url, client=polar_client) as outpost:
        await outpost.actor(external_customer_id="alice")
        for index in range(2):
            await outpost.track(_usage(f"event-{index}", 10))
        await _seal(redis, BUCKET + BUCKET_SIZE)
        ingested.update(f"event-{index}" for index in range(2))
        snapshots["external:alice:tokens"] = {
            **_sealing(2, 20),
            "cold_until": BUCKET + 2 * BUCKET_SIZE,
            "version": 1791807000000006,
        }
        await _deliver(outpost, changes, snapshots["external:alice:tokens"])

    span = confirming()[0]
    assert span.attributes is not None
    assert span.attributes["outpost.local.cold_until"] == BUCKET + BUCKET_SIZE
    assert span.attributes["outpost.local.count"] == 2
    assert span.attributes["outpost.local.sum"] == 20
    assert span.attributes["outpost.pending.confirmed"] == 2
    assert span.attributes["outpost.snapshot.delta"] is False


@pytest.mark.anyio
async def test_state_lives_a_day_refreshed_by_reads_writes_and_confirmations(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
) -> None:
    url, redis = redis_connection
    snapshots["external:alice:tokens"] = ALICE_SNAPSHOT
    snapshots["external:alice:credits"] = ALICE_CREDITS
    key = "outpost:v1:org-1:state:external:alice:tokens"
    written = datetime.datetime.fromisoformat("2026-10-12T12:10:00Z")
    event: EventInput = {
        "name": "call",
        "external_id": f"event-{next(_ids)}",
        "external_customer_id": "alice",
        "timestamp": written.isoformat(),
        "metadata": {"tokens": 3},
    }
    async with Outpost(url, client=polar_client) as outpost:
        await outpost.actor(external_customer_id="alice")
        meter = await outpost.meter(meter_id="meter", external_customer_id="alice")
        assert meter is not None and meter.balance == 7
        assert 0 < await redis.ttl(key) <= 86_400
        await redis.expire(key, 60)
        await outpost.track(event)
        assert await redis.ttl(key) > 60
        pending = f"outpost:v1:org-1:pending:external:alice:tokens:{get_bucket_start(written)}"
        assert 0 < await redis.ttl(pending) <= 3_900
        await redis.expire(key, 60)
        await outpost.on_ack([event])
        assert await redis.ttl(key) > 60


@pytest.mark.anyio
async def test_fails_when_polar_refuses_a_pull(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    refusal: dict[str, int | None],
) -> None:
    url, _ = redis_connection
    async with Outpost(url, client=polar_client) as outpost:
        refusal["status"] = 401
        await outpost._pull()
        with pytest.raises(PolarOutpostError, match="refused"):
            await outpost.actor(external_customer_id="alice")
        assert not outpost.connected


@pytest.mark.anyio
async def test_resumes_once_a_pull_succeeds_after_polar_refused_one(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    refusal: dict[str, int | None],
) -> None:
    url, redis = redis_connection
    await _seal(redis, BUCKET)
    async with Outpost(url, client=polar_client) as outpost:
        refusal["status"] = 401
        await outpost._pull()
        with pytest.raises(PolarOutpostError, match="refused"):
            await outpost.track(_usage("event-0", 10))
        refusal["status"] = None
        # Once the pull's backoff ends, the next pull succeeds and ends the failure.
        with anyio.fail_after(5):
            while not outpost.connected:
                await anyio.sleep(0.05)
        await outpost.track(_usage("event-0", 10))


@pytest.mark.anyio
@pytest.mark.parametrize(("status", "connected"), [(422, False), (429, True)])
async def test_fails_when_polar_rejects_a_pull_unless_it_only_slows_it_down(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    changes: dict[str, typing.Any],
    status: int,
    connected: bool,
) -> None:
    url, _ = redis_connection
    async with Outpost(url, client=polar_client) as outpost:
        changes["status"] = status
        await outpost._pull()
        assert outpost.connected is connected


@pytest.mark.anyio
async def test_fails_to_start_when_polar_refuses_outpost(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    refusal: dict[str, int | None],
) -> None:
    url, _ = redis_connection
    refusal["status"] = 403
    with pytest.raises(PolarOutpostError, match="refused"):
        async with Outpost(url, client=polar_client):
            pass


@pytest.mark.parametrize("nested", [False, True])
@pytest.mark.parametrize(
    ("error", "retryable"),
    [
        (RedisConnectionError("Disconnected"), True),
        (RedisTimeoutError("DNS resolution timed out"), True),
        (AuthenticationError("Invalid credentials"), False),
        (AuthorizationError("Access denied"), False),
        (ValueError("Invalid snapshot"), False),
        (ResponseError("Invalid command"), False),
        *((error, True) for error in READ_ONLY_ERRORS),
        (
            ExceptionGroup(
                "mixed", [RedisTimeoutError("Timeout"), ValueError("Invalid snapshot")]
            ),
            False,
        ),
    ],
)
def test_connection_errors(error: Exception, retryable: bool, nested: bool) -> None:
    if nested:
        error = ExceptionGroup("outer", [ExceptionGroup("inner", [error])])
    assert _is_transient_error(error) is retryable


@pytest.mark.anyio
@pytest.mark.parametrize("error_type", [RedisConnectionError, RedisTimeoutError])
async def test_snapshot_redis_error_keeps_serving(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
    monkeypatch: pytest.MonkeyPatch,
    error_type: type[Exception],
) -> None:
    url, redis = redis_connection
    snapshots["external:alice:tokens"] = ALICE_SNAPSHOT
    await _credit(redis, 10)
    async with Outpost(url, client=polar_client) as outpost:
        assert outpost._apply_snapshot is not None
        apply_snapshot = AsyncMock(
            wraps=outpost._apply_snapshot.__call__,
            side_effect=[error_type("DNS resolution timed out"), DEFAULT],
        )
        monkeypatch.setattr(outpost, "_apply_snapshot", apply_snapshot)
        await outpost.actor(external_customer_id="alice")
        await outpost.actor(external_customer_id="alice")
        # Asked again, the snapshot can arrive after the test's short snapshot timeout.
        with anyio.fail_after(1):
            while True:
                try:
                    meter = await outpost.meter(
                        meter_id="meter", external_customer_id="alice"
                    )
                    break
                except NotReadyError:
                    pass
        assert meter is not None and meter.consumed_units == 3
        await outpost.track(
            {
                "name": "call",
                "external_id": f"event-{next(_ids)}",
                "external_customer_id": "alice",
                "timestamp": "2026-10-12T12:10:00Z",
                "metadata": {"tokens": 5},
            }
        )
        meter = await outpost.meter(meter_id="meter", external_customer_id="alice")
        assert meter is not None and meter.consumed_units == 8
        assert meter.balance == 2
        assert outpost.connected
        assert apply_snapshot.await_count == 2


def test_redis_reconnect_backoff_stays_bounded() -> None:
    assert 1 <= RedisReconnectBackoff().compute(5000) <= 2


ALICE_SNAPSHOT: dict[str, typing.Any] = {
    "customer_id": None,
    "external_customer_id": "alice",
    "version": 1791807000000000,
    "cold_until": 1791806700000000,
    "count": 1,
    "sum": 3,
    "min": 3,
    "max": 3,
}
# Polar sends every unsealed credit: the snapshot covers everything up to its version.
# Polar sends only the sum of credits.
ALICE_CREDITS: dict[str, typing.Any] = {
    **ALICE_SNAPSHOT,
    "cold_until": ALICE_SNAPSHOT["version"],
    "count": 0,
    "sum": 10,
    "min": None,
    "max": None,
}


def read_outcomes(exported: list[MetricsData]) -> list[tuple[str, typing.Any]]:
    return [
        (
            point.attributes["outpost.read.operation"],
            point.attributes["outpost.read.outcome"],
        )
        for point in _data_points(exported, "outpost.read.duration")
    ]


@pytest.mark.anyio
async def test_cold_read_waits_for_the_snapshot(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
    exported_metrics: list[MetricsData],
) -> None:
    url, _ = redis_connection
    snapshots["external:alice:tokens"] = ALICE_SNAPSHOT
    snapshots["external:alice:credits"] = ALICE_CREDITS
    async with Outpost(url, client=polar_client) as outpost:
        await outpost.actor(external_customer_id="alice")
        meter = await outpost.meter(meter_id="meter", external_customer_id="alice")
    assert meter is not None
    assert meter.balance == 7
    assert read_outcomes(exported_metrics) == [
        ("actor", "ready"),
        ("meter", "ready"),
    ]


@pytest.mark.anyio
async def test_balance_is_the_credit_reducer_total_minus_usage(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
) -> None:
    url, _ = redis_connection
    snapshots["external:alice:tokens"] = ALICE_SNAPSHOT
    snapshots["external:alice:credits"] = {**ALICE_CREDITS, "sum": 50}
    async with Outpost(url, client=polar_client) as outpost:
        await outpost.actor(external_customer_id="alice")
        await outpost.track(
            {
                "name": "call",
                "external_id": f"event-{next(_ids)}",
                "external_customer_id": "alice",
                "timestamp": "2026-10-12T12:10:00Z",
                "metadata": {"tokens": 4},
            }
        )
        meter = await outpost.meter(meter_id="meter", external_customer_id="alice")
    assert meter is not None
    assert (meter.consumed_units, meter.credited_units, meter.balance) == (7, 50, 43)


@pytest.mark.anyio
@pytest.mark.parametrize(("version_offset", "credited"), [(1, 25), (-1, 10)])
async def test_a_pulled_credit_snapshot_updates_the_balance_unless_older(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
    changes: dict[str, typing.Any],
    exported_spans: list[ReadableSpan],
    version_offset: int,
    credited: int,
) -> None:
    url, _ = redis_connection
    snapshots["external:alice:tokens"] = ALICE_SNAPSHOT
    snapshots["external:alice:credits"] = ALICE_CREDITS
    version = ALICE_CREDITS["version"] + version_offset
    pushed = {
        **ALICE_CREDITS,
        "customer_exists": True,
        "reducer_id": "credits",
        "version": version,
        "cold_until": version,
        "sum": 25,
    }
    async with Outpost(url, client=polar_client) as outpost:
        await outpost.actor(external_customer_id="alice")
        await _deliver(outpost, changes, pushed)
        with anyio.fail_after(1):
            while (
                sum(span.name == "outpost.snapshot.received" for span in exported_spans)
                < 3
            ):
                await anyio.lowlevel.checkpoint()
        meter = await outpost.meter(meter_id="meter", external_customer_id="alice")
    assert meter is not None
    assert meter.credited_units == credited
    assert meter.balance == credited - 3


@pytest.mark.anyio
async def test_meter_without_a_credit_reducer_reads_no_credits(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    configuration: dict[str, typing.Any],
    snapshots: dict[str, dict[str, typing.Any]],
    exported_metrics: list[MetricsData],
) -> None:
    url, _ = redis_connection
    del configuration["reducers"][1]
    snapshots["external:alice:tokens"] = ALICE_SNAPSHOT
    async with Outpost(url, client=polar_client) as outpost:
        meter = await outpost.meter(meter_id="meter", external_customer_id="alice")
    assert meter is not None
    assert (meter.credited_units, meter.balance) == (0, -3)
    assert read_outcomes(exported_metrics) == [("meter", "ready")]


@pytest.fixture
def meter_versions(configuration: dict[str, typing.Any]) -> None:
    """Two versions of the `tokens` meter: `meter` before `meter-2`, the current one."""
    usage, credit = configuration["reducers"]
    usage["meters"] = [_meter("meter", "tokens", is_current=False)]
    configuration["reducers"] += [
        {**usage, "id": "tokens-2", "meters": [_meter("meter-2", "tokens")]},
        {
            **credit,
            "id": "credits-2",
            "meters": [_meter("meter-2")],
            "filter": {
                "conjunction": "and",
                "clauses": [
                    *credit["filter"]["clauses"][:2],
                    {"property": "meter_id", "operator": "eq", "value": "meter-2"},
                ],
            },
        },
    ]


SECOND_VERSION = {**ALICE_SNAPSHOT, "sum": 7, "min": 7, "max": 7}


@pytest.mark.anyio
@pytest.mark.usefixtures("meter_versions")
@pytest.mark.parametrize(
    ("billed", "meter_id", "consumed"),
    [("tokens", "meter", 3), ("tokens-2", "meter-2", 7), (None, "meter-2", 7)],
)
async def test_meter_by_external_id_reads_the_billed_version(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
    billed: str | None,
    meter_id: str,
    consumed: int,
) -> None:
    url, _ = redis_connection
    for reducer, snapshot in (
        ("tokens", ALICE_SNAPSHOT),
        ("credits", ALICE_CREDITS),
        ("tokens-2", SECOND_VERSION),
        ("credits-2", ALICE_CREDITS),
    ):
        snapshots[f"external:alice:{reducer}"] = {
            **snapshot,
            "is_billed": reducer == billed,
        }
    async with Outpost(url, client=polar_client) as outpost:
        meter = await outpost.meter(
            external_meter_id="tokens", external_customer_id="alice"
        )
    assert meter is not None
    assert (meter.meter_id, meter.consumed_units, meter.credited_units) == (
        meter_id,
        consumed,
        10,
    )


@pytest.mark.anyio
@pytest.mark.usefixtures("meter_versions")
async def test_meter_by_external_id_follows_a_move_that_leaves_usage_unchanged(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
    changes: dict[str, typing.Any],
) -> None:
    url, _ = redis_connection
    snapshots["external:alice:tokens"] = {**ALICE_SNAPSHOT, "is_billed": True}
    snapshots["external:alice:credits"] = ALICE_CREDITS
    snapshots["external:alice:tokens-2"] = SECOND_VERSION
    snapshots["external:alice:credits-2"] = ALICE_CREDITS
    version = ALICE_SNAPSHOT["version"] + 1
    async with Outpost(url, client=polar_client) as outpost:
        meter = await outpost.meter(
            external_meter_id="tokens", external_customer_id="alice"
        )
        assert meter is not None
        assert meter.meter_id == "meter"
        await _deliver(
            outpost,
            changes,
            {
                **ALICE_SNAPSHOT,
                "customer_exists": True,
                "reducer_id": "tokens",
                "version": version,
                "is_billed": False,
            },
            {
                **SECOND_VERSION,
                "customer_exists": True,
                "reducer_id": "tokens-2",
                "version": version,
                "is_billed": True,
            },
        )
        meter = await outpost.meter(
            external_meter_id="tokens", external_customer_id="alice"
        )
    assert meter is not None
    assert meter.meter_id == "meter-2"


@pytest.mark.anyio
async def test_meter_by_unknown_external_id_raises(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
) -> None:
    url, _ = redis_connection
    async with Outpost(url, client=polar_client) as outpost:
        with pytest.raises(UnknownMeterError):
            await outpost.meter(external_meter_id="other", external_customer_id="alice")


@pytest.mark.anyio
async def test_local_events_never_land_in_a_credit_reducer(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    configuration: dict[str, typing.Any],
) -> None:
    url, redis = redis_connection
    configuration["reducers"][1]["filter"] = {"conjunction": "and", "clauses": []}
    async with Outpost(url, client=polar_client) as outpost:
        await outpost.track(
            {
                "name": "meter.credited",
                "external_id": f"event-{next(_ids)}",
                "external_customer_id": "alice",
                "timestamp": TIMESTAMP,
                "metadata": {"meter_id": "meter", "units": 5, "tokens": 5},
            }
        )
    assert (
        await redis.hget(
            "outpost:v1:org-1:state:external:alice:tokens", f"bucket:{BUCKET}:sum"
        )
        == b"5"
    )
    assert not await redis.hexists(
        "outpost:v1:org-1:state:external:alice:credits", f"bucket:{BUCKET}:count"
    )
    assert not await redis.exists(
        f"outpost:v1:org-1:pending:external:alice:credits:{BUCKET}"
    )


@pytest.mark.anyio
async def test_unknown_meter_is_refused(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    exported_metrics: list[MetricsData],
) -> None:
    url, _ = redis_connection
    async with Outpost(url, client=polar_client) as outpost:
        with pytest.raises(UnknownMeterError):
            await outpost.meter(meter_id="other", external_customer_id="alice")
    assert read_outcomes(exported_metrics) == [("meter", "unknown_meter")]


@pytest.mark.anyio
async def test_failed_read_is_an_error(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    exported_metrics: list[MetricsData],
) -> None:
    url, _ = redis_connection
    async with Outpost(url, client=polar_client) as outpost:
        outpost._failure = PolarOutpostError("Outpost stopped")
        with pytest.raises(PolarOutpostError, match="Outpost stopped"):
            await outpost.meter(meter_id="meter", external_customer_id="alice")
        outpost._failure = None
    assert read_outcomes(exported_metrics) == [("meter", "error")]


@pytest.mark.anyio
async def test_unknown_customer_reads_none(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
    exported_metrics: list[MetricsData],
) -> None:
    url, _ = redis_connection
    snapshots["external:alice:tokens"] = {**ALICE_SNAPSHOT, "customer_exists": False}
    snapshots["external:alice:credits"] = {**ALICE_CREDITS, "customer_exists": False}
    async with Outpost(url, client=polar_client) as outpost:
        await outpost.actor(external_customer_id="alice")
        assert (
            await outpost.meter(meter_id="meter", external_customer_id="alice") is None
        )
    assert read_outcomes(exported_metrics) == [
        ("actor", "unknown_customer"),
        ("meter", "unknown_customer"),
    ]


@pytest.mark.anyio
async def test_missing_snapshot_times_out(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    exported_metrics: list[MetricsData],
) -> None:
    url, _ = redis_connection
    async with Outpost(url, client=polar_client) as outpost:
        await outpost.actor(external_customer_id="alice")
        with pytest.raises(PolarOutpostError, match="not ready"):
            await outpost.meter(meter_id="meter", external_customer_id="alice")
    assert read_outcomes(exported_metrics) == [
        ("actor", "not_ready"),
        ("meter", "not_ready"),
    ]


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("delay", "credited", "outcome"),
    # A balance without its credits would read as overdrawn: the read fails instead.
    [(0.05, 200, "ready"), (0.5, None, "not_ready")],
)
async def test_cold_read_waits_for_its_own_meter(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    configuration: dict[str, typing.Any],
    snapshots: dict[str, dict[str, typing.Any]],
    exported_metrics: list[MetricsData],
    delay: float,
    credited: int | None,
    outcome: str,
) -> None:
    url, redis = redis_connection
    await redis.hset(
        "outpost:v1:org-1:state:external:alice:tokens",
        mapping={"cold_until": BUCKET, "cold:sum": 3},
    )
    configuration["reducers"][0]["meters"].append(_meter("shared"))
    configuration["reducers"].append(
        {
            **configuration["reducers"][1],
            "id": "shared-credits",
            "meters": [_meter("shared")],
        }
    )
    snapshots["external:alice:tokens"] = ALICE_SNAPSHOT
    snapshots["external:alice:credits"] = {**ALICE_CREDITS, "sum": 100}
    snapshots["external:alice:shared-credits"] = {
        **ALICE_CREDITS,
        "sum": 200,
        "delay": delay,
    }
    async with Outpost(url, client=polar_client) as outpost:
        read = outpost.meter(meter_id="shared", external_customer_id="alice")
        if credited is None:
            with pytest.raises(PolarOutpostError, match="snapshot is not ready"):
                await read
        else:
            meter = await read
            assert meter is not None
            assert meter.credited_units == credited
    assert read_outcomes(exported_metrics) == [("meter", outcome)]


@pytest.mark.anyio
async def test_asks_polar_in_one_request_for_the_cold_customers_the_whole_fleet_reads(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
    meter_usage: dict[str, typing.Any],
) -> None:
    url, _ = redis_connection
    customers = ["alice", "bob", "carol"]
    for customer in customers:
        snapshots[f"external:{customer}:tokens"] = {
            **ALICE_SNAPSHOT,
            "external_customer_id": customer,
        }
        snapshots[f"external:{customer}:credits"] = {
            **ALICE_CREDITS,
            "external_customer_id": customer,
        }
    async with (
        Outpost(url, client=polar_client, snapshot_timeout=1) as first,
        Outpost(url, client=polar_client, snapshot_timeout=1) as second,
        Outpost(url, client=polar_client, snapshot_timeout=1) as third,
    ):
        await first._pull()
        async with anyio.create_task_group() as tasks:
            for outpost, customer in zip(
                (first, second, third), customers, strict=True
            ):
                tasks.start_soon(
                    functools.partial(
                        outpost.meter, external_customer_id=customer, meter_id="meter"
                    )
                )
    assert meter_usage["batches"] == [6]


@pytest.mark.anyio
async def test_asks_polar_again_for_a_batch_of_cold_customers_a_passing_error_failed(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
    meter_usage: dict[str, typing.Any],
) -> None:
    url, _ = redis_connection
    snapshots["external:alice:tokens"] = ALICE_SNAPSHOT
    snapshots["external:alice:credits"] = ALICE_CREDITS
    async with Outpost(url, client=polar_client, snapshot_timeout=2) as outpost:
        await outpost._pull()
        meter_usage["failures"] = 1
        assert await _consumed(outpost) == 3
    assert meter_usage["batches"] == [2, 2]


@pytest.mark.anyio
async def test_applies_the_cold_customers_it_asked_polar_for_side_by_side(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url, _ = redis_connection
    customers = [f"customer-{index}" for index in range(10)]
    for customer in customers:
        snapshots[f"external:{customer}:tokens"] = {
            **ALICE_SNAPSHOT,
            "external_customer_id": customer,
        }
        snapshots[f"external:{customer}:credits"] = {
            **ALICE_CREDITS,
            "external_customer_id": customer,
        }
    receive = Outpost._receive_snapshot
    applying = 0
    most = 0

    async def slow(outpost: Outpost, *args: typing.Any, **kwargs: typing.Any) -> bool:
        nonlocal applying, most
        applying += 1
        most = max(most, applying)
        await anyio.sleep(0.05)
        try:
            return await receive(outpost, *args, **kwargs)
        finally:
            applying -= 1

    monkeypatch.setattr(Outpost, "_receive_snapshot", slow)
    read: list[typing.Any] = []

    async def meter(outpost: Outpost, customer: str) -> None:
        read.append(
            await outpost.meter(external_customer_id=customer, meter_id="meter")
        )

    async with Outpost(url, client=polar_client, snapshot_timeout=2) as outpost:
        await outpost._pull()
        async with anyio.create_task_group() as tasks:
            for customer in customers:
                tasks.start_soon(meter, outpost, customer)
    assert most > 1
    assert len(read) == len(customers)
    assert all(value is not None for value in read)


@pytest.mark.anyio
async def test_asks_polar_for_a_few_batches_of_cold_customers_at_once(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
    meter_usage: dict[str, typing.Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url, _ = redis_connection
    monkeypatch.setattr("polar.outpost.client.SNAPSHOT_BATCH", 4)
    customers = [f"customer-{index}" for index in range(3)]
    for customer in customers:
        snapshots[f"external:{customer}:tokens"] = {
            **ALICE_SNAPSHOT,
            "external_customer_id": customer,
            "delay": 0.1,
        }
        snapshots[f"external:{customer}:credits"] = {
            **ALICE_CREDITS,
            "external_customer_id": customer,
        }
    async with Outpost(url, client=polar_client, snapshot_timeout=2) as outpost:
        await outpost._pull()
        async with anyio.create_task_group() as tasks:
            for customer in customers:
                tasks.start_soon(
                    functools.partial(
                        outpost.meter, external_customer_id=customer, meter_id="meter"
                    )
                )
    assert sorted(meter_usage["batches"], reverse=True) == [4, 2]
    assert meter_usage["most_in_flight"] == 2


@pytest.mark.anyio
async def test_reads_a_customer_a_pull_found_before_its_miss_backs_off(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    changes: dict[str, typing.Any],
) -> None:
    url, redis = redis_connection
    await redis.hset(
        "outpost:v1:org-1:state:external:alice:tokens",
        mapping={"cold_until": BUCKET, "cold:sum": 10},
    )
    await _credit(redis, 100)
    await redis.hset(
        "outpost:v1:org-1:missing:external:alice:tokens",
        "retry_at",
        (time.time() + 60) * 1000,
    )
    async with Outpost(url, client=polar_client) as outpost:
        assert (
            await outpost.meter(external_customer_id="alice", meter_id="meter") is None
        )
        await _deliver(outpost, changes, {**ALICE_SNAPSHOT, "reducer_id": "tokens"})
        assert await _consumed(outpost) == 3


@pytest.mark.anyio
async def test_unknown_customer_reads_its_value_once_created(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
    clock: types.SimpleNamespace,
) -> None:
    url, _ = redis_connection
    snapshots["external:alice:tokens"] = {**ALICE_SNAPSHOT, "customer_exists": False}
    snapshots["external:alice:credits"] = {**ALICE_CREDITS, "customer_exists": False}
    async with Outpost(url, client=polar_client, snapshot_timeout=2) as outpost:
        read = functools.partial(
            outpost.meter, meter_id="meter", external_customer_id="alice"
        )
        assert await read() is None
        snapshots["external:alice:tokens"] = ALICE_SNAPSHOT
        snapshots["external:alice:credits"] = ALICE_CREDITS
        clock.elapsed += 1
        with anyio.fail_after(1):
            while (meter := await read()) is None:
                await anyio.sleep(0.01)
    assert meter.balance == 7


@pytest.mark.anyio
async def test_asks_polar_about_an_unknown_customer_once_per_backoff(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
    polar_requests: list[tuple[str, typing.Any]],
    clock: types.SimpleNamespace,
) -> None:
    url, _ = redis_connection
    snapshots["external:alice:tokens"] = {**ALICE_SNAPSHOT, "customer_exists": False}
    snapshots["external:alice:credits"] = {**ALICE_CREDITS, "customer_exists": False}

    def asked() -> int:
        return len(_requested(polar_requests, "POST /v1/outpost/meter-usage"))

    async with (
        Outpost(url, client=polar_client) as first,
        Outpost(url, client=polar_client) as second,
    ):
        read = functools.partial(
            Outpost.meter, meter_id="meter", external_customer_id="alice"
        )
        assert await read(first) is None
        once = asked()
        # The other instance knows at once, and neither asks again before the backoff ends.
        assert await read(second) is None
        assert await read(first) is None
        assert asked() == once
        clock.elapsed += 1
        assert await read(second) is None
        assert asked() == 2 * once
        # The second miss waits twice as long.
        clock.elapsed += 1
        assert await read(first) is None
        assert asked() == 2 * once


@pytest.mark.anyio
async def test_redis_errors_raise_outpost_errors(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
    exported_metrics: list[MetricsData],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("polar.outpost.client.TIMEOUT", 0.2)
    url, redis = redis_connection
    server: FakeServer = redis.connection_pool.connection_kwargs["server"]
    snapshots["external:alice:tokens"] = ALICE_SNAPSHOT
    snapshots["external:alice:credits"] = ALICE_CREDITS
    async with Outpost(url, client=polar_client) as outpost:
        server.connected = False
        with pytest.raises(UnavailableRedisError):
            await outpost.meter(meter_id="meter", external_customer_id="alice")
        await outpost.flush_telemetry()
        assert read_outcomes(exported_metrics) == [("meter", "redis_unavailable")]
        with pytest.raises(UnavailableRedisError):
            await outpost.track(
                {
                    "name": "call",
                    "external_customer_id": "alice",
                    "external_id": "event",
                }
            )
        server.connected = True
        with anyio.fail_after(3):
            while True:
                try:
                    meter = await outpost.meter(
                        meter_id="meter", external_customer_id="alice"
                    )
                    break
                except PolarOutpostError:
                    await anyio.sleep(0.05)
    assert meter is not None
    assert meter.balance == 7


@pytest.mark.anyio
@pytest.mark.parametrize("error", READ_ONLY_ERRORS)
@pytest.mark.parametrize("runs_into", ["write", "pull"])
async def test_follows_a_failover(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    error: ResponseError,
    runs_into: str,
) -> None:
    url, _ = redis_connection
    event: EventInput = {
        "name": "call",
        "external_customer_id": "alice",
        "external_id": "event",
        "metadata": {"tokens": 5},
    }
    async with Outpost(url, client=polar_client) as outpost:
        fail_over(outpost._require_redis(), error)
        if runs_into == "write":
            with pytest.raises(UnavailableRedisError):
                await outpost.track(event)
        else:
            await outpost._pull()
        with anyio.fail_after(2):
            while not outpost.connected:
                await anyio.sleep(0.01)
        await outpost.track(event)


@pytest.mark.anyio
@pytest.mark.parametrize("error", READ_ONLY_ERRORS)
async def test_reconnects_after_a_failover_a_task_group_runs_into(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    error: ResponseError,
) -> None:
    url, _ = redis_connection
    async with Outpost(url, client=polar_client) as outpost:
        outpost._fail_unless_transient(ExceptionGroup("snapshots", [error]))
        assert not outpost.connected
        with anyio.fail_after(2):
            while not outpost.connected:
                await anyio.sleep(0.01)


@pytest.mark.anyio
async def test_starts_once_redis_accepts_the_connection_it_first_closed(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url, _ = redis_connection
    ping = Redis.ping
    attempts: list[None] = []

    async def closed_once(redis: Redis, *args: typing.Any) -> typing.Any:
        attempts.append(None)
        if len(attempts) == 1:
            raise RedisConnectionError("Connection closed by server.")
        return await ping(redis, *args)

    monkeypatch.setattr(Redis, "ping", closed_once)
    async with Outpost(url, client=polar_client) as outpost:
        assert outpost.connected
    assert len(attempts) >= 2


@pytest.mark.anyio
async def test_redis_unavailable_at_startup(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("polar.outpost.client.TIMEOUT", 0.3)
    url, redis = redis_connection
    server: FakeServer = redis.connection_pool.connection_kwargs["server"]
    server.connected = False
    with pytest.raises(UnavailableRedisError):
        async with Outpost(url, client=polar_client):
            pass


@pytest.mark.anyio
async def test_redis_outage_fails_fast(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    exported_metrics: list[MetricsData],
) -> None:
    url, redis = redis_connection
    server: FakeServer = redis.connection_pool.connection_kwargs["server"]
    async with Outpost(url, client=polar_client) as outpost:
        server.connected = False
        with pytest.raises(UnavailableRedisError):
            await outpost.meter(meter_id="meter", external_customer_id="bob")
        assert not outpost.connected
        with anyio.fail_after(0.5):
            with pytest.raises(UnavailableRedisError):
                await outpost.meter(meter_id="meter", external_customer_id="bob")
    assert read_outcomes(exported_metrics) == [("meter", "redis_unavailable")]


@pytest.mark.parametrize("value", ["abc", "Infinity", "NaN", "1e999"])
def test_decode_state_rejects_unparsable_values(value: str) -> None:
    with pytest.raises(ValueError):
        decode_state(["cold:sum", value])


# Fails the day a write stores a value that JSON and _number don't read the same way.
@pytest.mark.anyio
async def test_stored_values_parse_the_same_with_and_without_json(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
) -> None:
    url, redis = redis_connection
    key = "outpost:v1:org-1:state:external:alice:tokens"
    snapshots["external:alice:tokens"] = {
        "customer_id": None,
        "external_customer_id": "alice",
        "version": 1791807000000001,
        "cold_until": BUCKET,
        "count": 3,
        "sum": 0.30000000000000004,
        "min": -1e-7,
        "max": 1e21,
    }
    snapshots["external:alice:credits"] = {
        **snapshots["external:alice:tokens"],
        "cold_until": 1791807000000001,
        "sum": 2**53 + 2,
    }
    credits_key = "outpost:v1:org-1:state:external:alice:credits"
    async with Outpost(url, client=polar_client) as outpost:
        await outpost.actor(external_customer_id="alice")
        with anyio.fail_after(1):
            while not (
                await redis.hexists(key, "cold:sum")
                and await redis.hexists(credits_key, "cold:sum")
            ):
                await anyio.lowlevel.checkpoint()
        for tokens in (0, -0.0, 1, -2, 0.1, 0.2, 1e-7, 1e21, 2**53, -1.5e300):
            await outpost.track(
                {
                    "name": "call",
                    "external_id": f"event-{next(_ids)}",
                    "external_customer_id": "alice",
                    "timestamp": TIMESTAMP,
                    "metadata": {"tokens": tokens},
                }
            )
    for state_key in (key, credits_key):
        stored = await redis.hgetall(state_key)
        for field, value in stored.items():
            assert isinstance(value, bytes)
            assert (field, _number(value.decode())) == (field, json.loads(value))


async def _seed(redis: Redis) -> None:
    await redis.hset(
        "outpost:v1:org-1:state:external:alice:tokens",
        mapping={"cold_until": BUCKET, "cold:count": 10, "cold:sum": 10},
    )
    await _credit(redis, 100)


def _event(customer: str = "alice") -> EventInput:
    return {
        "name": "api_call",
        "external_id": f"event-{next(_ids)}",
        "external_customer_id": customer,
        "timestamp": TIMESTAMP,
        "metadata": {"tokens": 1},
    }


def _snapshot(customer: str, reducer: str, version: int) -> dict[str, typing.Any]:
    return {
        "customer_id": None,
        "external_customer_id": customer,
        "reducer_id": reducer,
        "cold_until": BUCKET,
        "version": version,
        "count": 1,
        "sum": 3,
        "min": 3,
        "max": 3,
    }


@pytest.mark.usefixtures("without_telemetry")
@pytest.mark.anyio
async def test_reads_a_meter_in_one_command(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    redis_commands: collections.Counter[str],
) -> None:
    url, redis = redis_connection
    await _seed(redis)
    async with Outpost(url, client=polar_client) as outpost:

        async def read() -> None:
            await outpost.meter(external_customer_id="alice", meter_id="meter")

        await read()
        assert await _cost(redis_commands, read) == {"evalsha": 1}


@pytest.mark.usefixtures("without_telemetry")
@pytest.mark.anyio
async def test_tracks_an_event_in_one_command(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    redis_commands: collections.Counter[str],
) -> None:
    url, redis = redis_connection
    await _seed(redis)
    async with Outpost(url, client=polar_client) as outpost:
        warm, measured = _event(), _event()
        await outpost.track(warm)
        assert await _cost(redis_commands, lambda: outpost.track(measured)) == {
            "evalsha": 1
        }


@pytest.mark.usefixtures("without_telemetry")
@pytest.mark.anyio
async def test_warms_a_known_customer_over_eleven_reducers_in_one_command(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    redis_commands: collections.Counter[str],
    configuration: dict[str, typing.Any],
    snapshots: dict[str, dict[str, typing.Any]],
) -> None:
    url, redis = redis_connection
    usage, credit = configuration["reducers"]
    configuration["reducers"] = [
        {**usage, "id": f"tokens-{index}", "meters": [_meter(f"meter-{index}")]}
        for index in range(10)
    ] + [credit]
    for reducer in configuration["reducers"]:
        for customer in ("alice", "bob"):
            snapshots[f"external:{customer}:{reducer['id']}"] = _snapshot(
                customer, reducer["id"], BUCKET + 1
            )
    async with Outpost(url, client=polar_client) as outpost:
        await outpost.actor(external_customer_id="bob")
        await outpost.actor(external_customer_id="alice")
        # The cold fetch lets go of its lock after the reads it served returned.
        with anyio.fail_after(1):
            while await redis.exists(outpost._cold_lock_key):
                await anyio.sleep(0.01)
        await anyio.wait_all_tasks_blocked()
        assert await _cost(
            redis_commands, lambda: outpost.actor(external_customer_id="alice")
        ) == {"evalsha": 1}


@pytest.mark.usefixtures("without_telemetry")
@pytest.mark.anyio
async def test_pulls_and_applies_a_snapshot_in_six_commands(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    redis_commands: collections.Counter[str],
    changes: dict[str, typing.Any],
) -> None:
    url, redis = redis_connection
    await _seed(redis)
    async with Outpost(url, client=polar_client) as outpost:
        await outpost.meter(external_customer_id="alice", meter_id="meter")
        await _deliver(outpost, changes, _snapshot("alice", "tokens", BUCKET + 4))
        changes["changes"].append(_snapshot("alice", "tokens", BUCKET + 5))
        assert await _cost(redis_commands, outpost._pull) == {
            "hget": 2,
            "set": 1,
            "evalsha": 3,
        }


@pytest.mark.usefixtures("without_telemetry")
@pytest.mark.anyio
async def test_applies_each_snapshot_of_a_page_in_two_commands(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    redis_commands: collections.Counter[str],
    changes: dict[str, typing.Any],
) -> None:
    url, redis = redis_connection
    customers = ("alice", "bob", "carol")
    for customer in customers:
        await redis.hset(
            f"outpost:v1:org-1:state:external:{customer}:tokens", "cold_until", BUCKET
        )
    async with Outpost(url, client=polar_client) as outpost:
        # A first page opens the connections the snapshots apply over side by side.
        await _deliver(
            outpost,
            changes,
            *(_snapshot(customer, "tokens", BUCKET + 4) for customer in customers),
        )
        changes["changes"].extend(
            _snapshot(customer, "tokens", BUCKET + 5) for customer in customers
        )
        assert await _cost(redis_commands, outpost._pull) == {
            "hget": 2,
            "set": 1,
            "evalsha": 1 + 2 * len(customers),
        }


@pytest.mark.usefixtures("without_telemetry")
@pytest.mark.anyio
async def test_lets_the_instances_that_lose_the_pull_go_on_without_polling_its_lock(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    redis_commands: collections.Counter[str],
    changes: dict[str, typing.Any],
) -> None:
    url, redis = redis_connection
    async with (
        Outpost(url, client=polar_client) as first,
        Outpost(url, client=polar_client) as second,
        Outpost(url, client=polar_client) as third,
    ):
        # Due, not stale: no read waits for the pull. A stale one still makes the losers wait.
        await redis.hset(
            "outpost:v1:org-1:pull", "pulled_at", time.time() * 1000 - 31_000
        )
        changes["delay"] = 0.2

        async def refresh() -> None:
            async with anyio.create_task_group() as group:
                for outpost in (first, second, third):
                    group.start_soon(outpost._refresh)
            # The pulls run in the background: the winner's ends after Polar answers.
            await anyio.sleep(0.3)

        cost = await _cost(redis_commands, refresh)
    assert cost["set"] == 3
    assert "exists" not in cost


@pytest.mark.anyio
async def test_measures_the_size_of_redis_from_the_instance_that_pulled_alone(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    redis_commands: collections.Counter[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url, _ = redis_connection

    # fakeredis has no INFO memory: the command still goes out, and reports nothing.
    async def info(self: Redis, section: str) -> dict[str, int]:
        with contextlib.suppress(ResponseError):
            await self.execute_command("INFO", section)
        return {"used_memory": 0}

    monkeypatch.setattr(Redis, "info", info)
    async with (
        Outpost(url, client=polar_client) as first,
        Outpost(url, client=polar_client) as second,
        Outpost(url, client=polar_client) as third,
    ):

        async def pull() -> None:
            async with anyio.create_task_group() as group:
                for outpost in (first, second, third):
                    group.start_soon(outpost._pull)
            # The instance that pulled measures Redis in the background.
            await anyio.sleep(0.1)

        cost = await _cost(redis_commands, pull)
    assert (cost["info"], cost["dbsize"]) == (1, 1)


@pytest.mark.anyio
async def test_pushes_an_instances_telemetry_in_one_command(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    redis_commands: collections.Counter[str],
) -> None:
    url, redis = redis_connection
    async with Outpost(url, client=polar_client) as outpost:

        async def push(name: str) -> None:
            outpost._telemetry_buffer.add("spans", f"{name}-span;".encode())
            outpost._telemetry_buffer.add("metrics", f"{name}-metric;".encode())
            await outpost._push_telemetry()

        await push("first")
        assert await _cost(redis_commands, lambda: push("second")) == {"evalsha": 1}
        for kind in ("span", "metric"):
            assert await redis.lrange(f"outpost:v1:org-1:telemetry:{kind}s", 0, -1) == [
                f"first-{kind};".encode(),
                f"second-{kind};".encode(),
            ]


@pytest.mark.usefixtures("without_telemetry")
@pytest.mark.anyio
async def test_lets_the_readers_of_a_cold_customer_wait_on_its_fetch_then_read_it_once(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    redis_commands: collections.Counter[str],
    snapshots: dict[str, dict[str, typing.Any]],
) -> None:
    url, _ = redis_connection
    for reducer in ("tokens", "credits"):
        snapshots[f"external:alice:{reducer}"] = {
            **_snapshot("alice", reducer, BUCKET + 1),
            "delay": 0.08,
        }
    async with (
        Outpost(url, client=polar_client, snapshot_timeout=2) as first,
        Outpost(url, client=polar_client, snapshot_timeout=2) as second,
    ):

        async def read() -> None:
            async with anyio.create_task_group() as group:
                for outpost in (first, second):
                    group.start_soon(
                        functools.partial(
                            outpost.meter,
                            external_customer_id="alice",
                            meter_id="meter",
                        )
                    )

        cost = await _cost(redis_commands, read)
    assert cost["evalsha"] + cost.get("eval", 0) <= 15
    assert cost["hget"] <= 2 * (0.08 / 0.025 + 6)


@pytest.mark.usefixtures("without_telemetry")
@pytest.mark.anyio
async def test_waits_on_a_cold_customers_fetch_at_the_same_cost_however_many_reads_wait(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    redis_commands: collections.Counter[str],
    snapshots: dict[str, dict[str, typing.Any]],
) -> None:
    url, redis = redis_connection
    for reducer in ("tokens", "credits"):
        snapshots[f"external:alice:{reducer}"] = {
            **_snapshot("alice", reducer, BUCKET + 1),
            "delay": 0.5,
        }
    async with (
        Outpost(url, client=polar_client, snapshot_timeout=2) as first,
        Outpost(url, client=polar_client, snapshot_timeout=2) as second,
        anyio.create_task_group() as group,
    ):
        group.start_soon(
            functools.partial(
                first.meter, external_customer_id="alice", meter_id="meter"
            )
        )
        with anyio.fail_after(5):
            while not await redis.exists(
                "outpost:v1:org-1:fetch:external:alice:tokens"
            ):
                await anyio.sleep(0.005)
        reads: list[float | None] = []

        async def read() -> None:
            meter = await second.meter(external_customer_id="alice", meter_id="meter")
            reads.append(None if meter is None else meter.consumed_units)

        async def wait() -> None:
            async with anyio.create_task_group() as readers:
                for _ in range(20):
                    readers.start_soon(read)

        cost = await _cost(redis_commands, wait)
    assert reads == [3] * 20
    # One poller per instance: the first waits on its own fetch, the second on the first's.
    polls = sum(cost.get(command, 0) for command in ("exists", "get", "hget"))
    assert polls <= 2 * (0.5 / 0.025 + 2)


def _granted(benefit_id: str, **fields: typing.Any) -> dict[str, typing.Any]:
    return {
        "id": benefit_id,
        "external_id": None,
        "member_id": None,
        "external_member_id": None,
        **fields,
    }


@pytest.mark.anyio
async def test_checks_a_benefit_with_a_redis_that_decodes_responses(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    benefit_grants: dict[str, typing.Any],
) -> None:
    _, redis = redis_connection
    benefit_grants["benefits"] = [_granted("pro")]
    pool = _fake_redis_pool(
        redis.connection_pool.connection_kwargs["server"], decode_responses=True
    )
    async with (
        Redis.from_pool(pool) as caller_redis,
        Outpost(caller_redis, client=polar_client) as outpost,
    ):
        assert await outpost.benefit(external_customer_id="alice", benefit_id="pro")


@pytest.mark.anyio
async def test_checks_the_benefits_polar_grants_the_customer(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    polar_requests: list[tuple[str, typing.Any]],
    benefit_grants: dict[str, typing.Any],
) -> None:
    url, _ = redis_connection
    benefit_grants["benefits"] = [_granted("pro", external_id="pro-plan")]
    async with Outpost(url, client=polar_client) as outpost:
        assert await outpost.benefit(external_customer_id="alice", benefit_id="pro")
        assert await outpost.benefit(
            external_customer_id="alice", external_benefit_id="pro-plan"
        )
        assert not await outpost.benefit(
            external_customer_id="alice", benefit_id="beta"
        )
    assert _requested(polar_requests, "POST /v1/outpost/benefit-grants") == [
        [{"external_customer_id": "alice"}]
    ]


@pytest.mark.anyio
async def test_returns_the_granted_benefit_with_its_metadata(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    configuration: dict[str, typing.Any],
    benefit_grants: dict[str, typing.Any],
) -> None:
    url, _ = redis_connection
    configuration["benefits"] = [
        {"id": "pro-v1", "external_id": "pro-plan", "metadata": {"fees_percent": 5}},
        {"id": "pro-v2", "external_id": "pro-plan", "metadata": {"fees_percent": 3}},
    ]
    benefit_grants["benefits"] = [_granted("pro-v1", external_id="pro-plan")]
    expected = GrantedBenefit(
        id="pro-v1", external_id="pro-plan", metadata={"fees_percent": 5}
    )
    async with Outpost(url, client=polar_client) as outpost:
        assert (
            await outpost.benefit(external_customer_id="alice", benefit_id="pro-v1")
            == expected
        )
        assert (
            await outpost.benefit(
                external_customer_id="alice", external_benefit_id="pro-plan"
            )
            == expected
        )
        assert (
            await outpost.benefit(external_customer_id="alice", benefit_id="pro-v2")
            is None
        )


@pytest.mark.anyio
async def test_returns_a_benefit_the_configuration_does_not_hold_yet_without_metadata(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    benefit_grants: dict[str, typing.Any],
) -> None:
    url, _ = redis_connection
    benefit_grants["benefits"] = [_granted("pro", external_id="pro-plan")]
    async with Outpost(url, client=polar_client) as outpost:
        assert await outpost.benefit(
            external_customer_id="alice", external_benefit_id="pro-plan"
        ) == GrantedBenefit(id="pro", external_id="pro-plan", metadata={})


@pytest.mark.anyio
async def test_checks_a_seat_for_the_member_who_holds_it(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    benefit_grants: dict[str, typing.Any],
) -> None:
    url, _ = redis_connection
    benefit_grants["benefits"] = [
        _granted("seat", member_id="member-bob", external_member_id="bob"),
        _granted("team"),
    ]
    async with Outpost(url, client=polar_client) as outpost:

        async def check(benefit_id: str, member: str | None) -> bool:
            held = await outpost.benefit(
                external_customer_id="alice",
                external_member_id=member,
                benefit_id=benefit_id,
            )
            return held is not None

        assert await check("seat", "bob")
        assert not await check("seat", "carol")
        assert await check("team", "carol")
        assert await check("seat", None)


@pytest.mark.anyio
async def test_checks_no_benefit_for_a_customer_polar_does_not_know(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
) -> None:
    url, _ = redis_connection
    async with Outpost(url, client=polar_client) as outpost:
        assert not await outpost.benefit(external_customer_id="alice", benefit_id="pro")


@pytest.mark.anyio
async def test_revokes_a_benefit_a_pulled_change_takes_away(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    polar_requests: list[tuple[str, typing.Any]],
    changes: dict[str, typing.Any],
    benefit_grants: dict[str, typing.Any],
) -> None:
    url, _ = redis_connection
    benefit_grants["benefits"] = [_granted("pro")]
    async with Outpost(url, client=polar_client) as outpost:
        assert await outpost.benefit(external_customer_id="alice", benefit_id="pro")
        changes["grants"].append(
            {
                "customer_id": None,
                "external_customer_id": "alice",
                "customer_exists": True,
                "version": 2,
                "benefits": [],
            }
        )
        await outpost._pull()
        assert not await outpost.benefit(external_customer_id="alice", benefit_id="pro")
    assert len(_requested(polar_requests, "POST /v1/outpost/benefit-grants")) == 1


@pytest.mark.anyio
async def test_serves_grants_a_reset_left_unconfirmed_while_polar_confirms_them(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    changes: dict[str, typing.Any],
    benefit_grants: dict[str, typing.Any],
) -> None:
    url, _ = redis_connection
    benefit_grants["benefits"] = [_granted("pro")]
    async with Outpost(url, client=polar_client) as outpost:

        async def check() -> GrantedBenefit | None:
            return await outpost.benefit(external_customer_id="alice", benefit_id="pro")

        assert await check()
        benefit_grants["benefits"] = []
        changes["reset"] = True
        await outpost._pull()
        assert await check()
        with anyio.fail_after(1):
            while await check():
                await anyio.lowlevel.checkpoint()


@pytest.mark.anyio
async def test_asks_polar_for_grants_apart_from_meters_in_the_same_fetch(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    polar_requests: list[tuple[str, typing.Any]],
    snapshots: dict[str, dict[str, typing.Any]],
    benefit_grants: dict[str, typing.Any],
) -> None:
    url, _ = redis_connection
    snapshots["external:alice:tokens"] = ALICE_SNAPSHOT
    snapshots["external:alice:credits"] = ALICE_CREDITS
    benefit_grants["benefits"] = [_granted("pro")]
    checked: list[GrantedBenefit | None] = []
    async with Outpost(url, client=polar_client) as outpost:

        async def check() -> None:
            checked.append(
                await outpost.benefit(external_customer_id="alice", benefit_id="pro")
            )

        async with anyio.create_task_group() as group:
            group.start_soon(_consumed, outpost)
            group.start_soon(check)
    assert checked == [GrantedBenefit(id="pro", external_id=None, metadata={})]
    assert _requested(polar_requests, "POST /v1/outpost/benefit-grants") == [
        [{"external_customer_id": "alice"}]
    ]
    assert sorted(
        body["reducer_id"]
        for body in _requested(polar_requests, "POST /v1/outpost/meter-usage")
    ) == ["credits", "tokens"]


GRANTS_KEY = "outpost:v1:org-1:grants:external:alice"
GRANTS_MISSING_KEY = "outpost:v1:org-1:missing:external:alice:grants"


async def _apply_grants(
    redis: Redis, pulled: bool, version: int, reset: str, *benefits: str
) -> typing.Any:
    return await redis.eval(
        APPLY_GRANTS_SCRIPT,
        2,
        GRANTS_KEY,
        GRANTS_MISSING_KEY,
        "1" if pulled else "",
        version,
        reset,
        *benefits,
    )


async def _read_grants(redis: Redis, *fields: str) -> typing.Any:
    return await redis.eval(
        READ_GRANTS_SCRIPT,
        3,
        GRANTS_KEY,
        GRANTS_MISSING_KEY,
        "outpost:v1:org-1:pull",
        *fields,
    )


@pytest.mark.anyio
async def test_grants_hold_polars_snapshot_and_know_the_customer_again(
    redis_connection: tuple[str, Redis],
) -> None:
    _, redis = redis_connection
    await redis.hset(GRANTS_MISSING_KEY, "retry_at", "123")
    assert (
        await _apply_grants(
            redis, False, 1, "2", "id:pro", "pro", "external:pro-plan", "pro"
        )
        == 1
    )
    assert await redis.hgetall(GRANTS_KEY) == {
        b"version": b"1",
        b"reset": b"2",
        b"id:pro": b"pro",
        b"external:pro-plan": b"pro",
    }
    assert not await redis.exists(GRANTS_MISSING_KEY)


@pytest.mark.anyio
async def test_grants_keep_the_newest_snapshot(
    redis_connection: tuple[str, Redis],
) -> None:
    _, redis = redis_connection
    await _apply_grants(redis, False, 1, "2", "id:pro", "pro", "id:beta", "beta")
    await _apply_grants(redis, False, 2, "", "id:beta", "beta")
    assert await _apply_grants(redis, False, 1, "", "id:pro", "pro") == 0
    assert await redis.hgetall(GRANTS_KEY) == {b"version": b"2", b"id:beta": b"beta"}


@pytest.mark.anyio
async def test_grants_skip_a_pulled_snapshot_of_a_customer_nobody_reads(
    redis_connection: tuple[str, Redis],
) -> None:
    _, redis = redis_connection
    assert await _apply_grants(redis, True, 1, "", "id:pro", "pro") == 0
    assert not await redis.exists(GRANTS_KEY)


@pytest.mark.anyio
async def test_grants_read_the_benefit_of_the_first_asked_field_held(
    redis_connection: tuple[str, Redis],
) -> None:
    _, redis = redis_connection
    await _apply_grants(redis, False, 1, "2", "id:pro:", "pro", "id:pro:x:bob", "pro")
    await redis.expire(GRANTS_KEY, 10)
    await redis.hset("outpost:v1:org-1:pull", mapping={"reset": "2", "fetched": "5"})
    assert await _read_grants(redis, "id:pro:x:alice", "id:pro:") == [
        None,
        b"1",
        b"2",
        b"pro",
        b"2",
        b"5",
    ]
    assert await _read_grants(redis, "id:beta") == [None, b"1", b"2", None, b"2", b"5"]
    assert await redis.ttl(GRANTS_KEY) > 10


@pytest.mark.anyio
async def test_grants_of_a_customer_polar_has_no_snapshot_of_are_not_ready(
    redis_connection: tuple[str, Redis],
) -> None:
    _, redis = redis_connection
    await redis.hset(GRANTS_MISSING_KEY, "retry_at", "123")
    assert await _read_grants(redis, "id:pro") == [b"123", None, None, None, None, None]


STATE_WEBHOOKS = json.loads(
    pathlib.Path(__file__).with_name("state_webhooks.json").read_text()
)


def _state_changed(
    version: int | None, grants: list[dict[str, typing.Any]], **data: typing.Any
) -> WebhookPayload:
    """`version` is the webhook's timestamp, in microseconds since the epoch."""
    event = copy.deepcopy(STATE_WEBHOOKS["event"])
    if version is not None:
        epoch = datetime.datetime(1970, 1, 1, tzinfo=datetime.UTC)
        timestamp = epoch + datetime.timedelta(microseconds=version)
        event["timestamp"] = timestamp.isoformat().replace("+00:00", "Z")
    event["data"].update(
        data,
        granted_benefits=[{**STATE_WEBHOOKS["grant"], **grant} for grant in grants],
    )
    return deserialize(event, WebhookPayload)


@pytest.mark.parametrize("case", STATE_WEBHOOKS["cases"], ids=lambda case: case["name"])
def test_maps_a_state_webhook_to_its_grants_snapshots(
    case: dict[str, typing.Any],
) -> None:
    event = _state_changed(None, case["grants"], **case["data"])
    assert grants_snapshots(event) == case["snapshots"]


@pytest.mark.anyio
async def test_applies_a_granted_benefit_without_asking_polar(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    polar_requests: list[tuple[str, typing.Any]],
    benefit_grants: dict[str, typing.Any],
) -> None:
    url, _ = redis_connection
    benefit_grants["benefits"] = []
    async with Outpost(url, client=polar_client) as outpost:
        assert not await outpost.benefit(external_customer_id="alice", benefit_id="pro")
        await outpost._apply(_state_changed(2, [{}]))
        assert await outpost.benefit(external_customer_id="alice", benefit_id="pro")
    assert len(_requested(polar_requests, "POST /v1/outpost/benefit-grants")) == 1


@pytest.mark.anyio
async def test_applies_a_revoked_benefit_at_once(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    benefit_grants: dict[str, typing.Any],
) -> None:
    url, _ = redis_connection
    benefit_grants["benefits"] = [_granted("pro")]
    async with Outpost(url, client=polar_client) as outpost:
        assert await outpost.benefit(external_customer_id="alice", benefit_id="pro")
        await outpost._apply(_state_changed(2, []))
        assert not await outpost.benefit(external_customer_id="alice", benefit_id="pro")


@pytest.mark.anyio
async def test_applies_no_state_older_than_the_one_outpost_holds(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    benefit_grants: dict[str, typing.Any],
) -> None:
    url, _ = redis_connection
    benefit_grants["benefits"] = []
    async with Outpost(url, client=polar_client) as outpost:
        assert not await outpost.benefit(external_customer_id="alice", benefit_id="pro")
        await outpost._apply(_state_changed(3, [{}]))
        await outpost._apply(_state_changed(2, []))
        assert await outpost.benefit(external_customer_id="alice", benefit_id="pro")


@pytest.mark.anyio
async def test_keeps_an_applied_state_over_an_older_pulled_change(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    changes: dict[str, typing.Any],
    benefit_grants: dict[str, typing.Any],
) -> None:
    url, _ = redis_connection
    benefit_grants["benefits"] = []
    async with Outpost(url, client=polar_client) as outpost:
        assert not await outpost.benefit(external_customer_id="alice", benefit_id="pro")
        await outpost._apply(_state_changed(3, [{}]))
        changes["grants"].append(
            {
                "customer_id": None,
                "external_customer_id": "alice",
                "customer_exists": True,
                "version": 2,
                "benefits": [],
            }
        )
        await outpost._pull()
        assert await outpost.benefit(external_customer_id="alice", benefit_id="pro")


@pytest.mark.anyio
async def test_applies_a_deleted_customer_without_its_grants(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    benefit_grants: dict[str, typing.Any],
) -> None:
    url, redis = redis_connection
    benefit_grants["benefits"] = [_granted("pro")]
    async with Outpost(url, client=polar_client) as outpost:
        assert await outpost.benefit(external_customer_id="alice", benefit_id="pro")
        await outpost._apply(_state_changed(2, [{}], deleted_at="2026-12-10T12:00:00Z"))
        assert not await redis.exists(GRANTS_KEY)
        assert not await outpost.benefit(external_customer_id="alice", benefit_id="pro")


@pytest.mark.anyio
async def test_applies_nothing_while_redis_is_out_of_reach(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
) -> None:
    url, redis = redis_connection
    server: FakeServer = redis.connection_pool.connection_kwargs["server"]
    async with Outpost(url, client=polar_client) as outpost:
        server.connected = False
        with pytest.raises(UnavailableRedisError):
            await outpost._apply(_state_changed(2, [{}]))


@pytest.mark.anyio
async def test_applies_nothing_for_a_customer_nobody_here_read(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    benefit_grants: dict[str, typing.Any],
) -> None:
    url, redis = redis_connection
    benefit_grants["benefits"] = []
    async with Outpost(url, client=polar_client) as outpost:
        await outpost._apply(_state_changed(2, [{}]))
    assert not await redis.exists(GRANTS_KEY)


@pytest.mark.anyio
async def test_applies_a_credit_without_asking_polar(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    polar_requests: list[tuple[str, typing.Any]],
    snapshots: dict[str, dict[str, typing.Any]],
) -> None:
    url, _ = redis_connection
    snapshots["external:alice:tokens"] = ALICE_SNAPSHOT
    snapshots["external:alice:credits"] = ALICE_CREDITS
    async with Outpost(url, client=polar_client) as outpost:
        await outpost.actor(external_customer_id="alice")
        meter = await outpost.meter(meter_id="meter", external_customer_id="alice")
        assert meter is not None and meter.credited_units == 10
        asked = len(_requested(polar_requests, "POST /v1/outpost/meter-usage"))
        await outpost._apply(
            _state_changed(
                ALICE_CREDITS["version"] + 1,
                [],
                active_meters=[{**STATE_WEBHOOKS["meter"], "credited_units": 150}],
            )
        )
        meter = await outpost.meter(meter_id="meter", external_customer_id="alice")
    assert meter is not None
    assert (meter.credited_units, meter.balance) == (150, 147)
    assert len(_requested(polar_requests, "POST /v1/outpost/meter-usage")) == asked


@pytest.mark.anyio
async def test_applies_a_credit_without_losing_local_usage(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
) -> None:
    url, _ = redis_connection
    snapshots["external:alice:tokens"] = ALICE_SNAPSHOT
    snapshots["external:alice:credits"] = ALICE_CREDITS
    async with Outpost(url, client=polar_client) as outpost:
        await outpost.actor(external_customer_id="alice")
        await outpost.track(
            {
                "name": "call",
                "external_id": f"event-{next(_ids)}",
                "external_customer_id": "alice",
                "timestamp": "2026-10-12T12:10:00Z",
                "metadata": {"tokens": 4},
            }
        )
        await outpost._apply(
            _state_changed(
                ALICE_CREDITS["version"] + 1,
                [],
                active_meters=[{**STATE_WEBHOOKS["meter"], "credited_units": 150}],
            )
        )
        meter = await outpost.meter(meter_id="meter", external_customer_id="alice")
    assert meter is not None
    assert (meter.consumed_units, meter.credited_units, meter.balance) == (7, 150, 143)


@pytest.mark.anyio
async def test_applies_the_sum_polar_sent_without_changing_the_credits(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
    snapshots: dict[str, dict[str, typing.Any]],
    exported_spans: list[ReadableSpan],
) -> None:
    url, _ = redis_connection
    snapshots["external:alice:tokens"] = ALICE_SNAPSHOT
    snapshots["external:alice:credits"] = ALICE_CREDITS
    async with Outpost(url, client=polar_client) as outpost:
        await outpost.actor(external_customer_id="alice")
        await outpost.meter(meter_id="meter", external_customer_id="alice")
        exported_spans.clear()
        await outpost._apply(
            _state_changed(
                ALICE_CREDITS["version"] + 1,
                [],
                active_meters=[
                    {**STATE_WEBHOOKS["meter"], "credited_units": ALICE_CREDITS["sum"]}
                ],
            )
        )
    [span] = [
        span
        for span in exported_spans
        if span.name == "outpost.snapshot.received"
        and span.attributes is not None
        and span.attributes["outpost.reducer_id"] == "credits"
    ]
    assert span.attributes is not None
    assert span.attributes["outpost.snapshot.delta"] is False


@pytest.mark.anyio
async def test_refuses_a_state_sent_before_api_version_2027_01(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
) -> None:
    url, _ = redis_connection
    async with Outpost(url, client=polar_client) as outpost:
        grant = types.SimpleNamespace(benefit_id="pro", external_benefit_id=None)
        event = types.SimpleNamespace(
            type="customer.state_changed",
            data=types.SimpleNamespace(granted_benefits=[grant]),
        )
        with pytest.raises(ValueError, match="2027-01"):
            await outpost._apply(event)


@pytest.mark.anyio
async def test_applies_nothing_for_any_other_event(
    redis_connection: tuple[str, Redis],
    polar_client: httpx2.AsyncClient,
) -> None:
    url, _ = redis_connection
    async with Outpost(url, client=polar_client) as outpost:
        assert (
            await outpost._apply(types.SimpleNamespace(type="customer.updated")) is None
        )
