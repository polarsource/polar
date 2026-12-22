import gzip
import json
from typing import Any

import pytest
from google.protobuf import json_format
from httpx2 import AsyncClient, Response
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import (
    ExportTraceServiceRequest,
)
from pytest_mock import MockerFixture

from polar.auth.scope import Scope
from polar.config import settings
from polar.event.repository import EventRepository
from polar.event.service import event as event_service
from polar.models import Customer, Event, Organization
from polar.models.event import EventSource
from polar.postgres import AsyncSession
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_customer
from tests.otlp.helpers import load, with_attributes

URL = "/v1/otlp/v1/traces"
JSON = {"Content-Type": "application/json"}
PROTOBUF = {"Content-Type": "application/x-protobuf"}
GZIP = {"Content-Encoding": "gzip"}

ORGANIZATION = AuthSubjectFixture(subject="organization", scopes={Scope.events_write})


def json_body(payload: Any = None) -> bytes:
    if payload is None:
        payload = load("vercel/user_and_tags.request")
    return json.dumps(payload).encode()


def protobuf_body() -> bytes:
    payload = load("vercel/user_and_tags.request")
    return json_format.ParseDict(
        payload, ExportTraceServiceRequest()
    ).SerializeToString()


async def export(
    client: AsyncClient, body: bytes, headers: dict[str, str] = JSON
) -> Response:
    return await client.post(URL, content=body, headers=headers)


async def get_events(session: AsyncSession, organization: Organization) -> list[Event]:
    await event_service.move_staged_events(session, 1000)
    repository = EventRepository.from_session(session)
    statement = repository.get_base_statement().where(
        Event.organization_id == organization.id
    )
    return list(await repository.get_all(statement))


@pytest.fixture
async def trace_ingestion_enabled(
    save_fixture: SaveFixture, organization: Organization
) -> None:
    organization.feature_settings = {
        **organization.feature_settings,
        "trace_ingestion_enabled": True,
    }
    await save_fixture(organization)


@pytest.fixture
async def gateway_customer(
    save_fixture: SaveFixture, organization: Organization
) -> Customer:
    return await create_customer(
        save_fixture, organization=organization, external_id="customer_123"
    )


@pytest.mark.anyio
class TestExportTraces:
    async def test_anonymous(self, client: AsyncClient) -> None:
        assert (await export(client, json_body())).status_code == 401

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user", scopes={Scope.events_write}),
        AuthSubjectFixture(subject="organization", scopes={Scope.events_read}),
    )
    async def test_not_permitted(self, client: AsyncClient) -> None:
        assert (await export(client, json_body())).status_code in (401, 403)

    @pytest.mark.auth(ORGANIZATION)
    async def test_not_enabled(
        self, client: AsyncClient, session: AsyncSession, organization: Organization
    ) -> None:
        assert (await export(client, json_body())).status_code == 404
        assert await get_events(session, organization) == []

    @pytest.mark.auth(ORGANIZATION)
    @pytest.mark.usefixtures("trace_ingestion_enabled")
    @pytest.mark.parametrize(
        ("body", "headers", "expected"),
        [
            pytest.param(json_body(), JSON, b"{}", id="json"),
            pytest.param(
                json_body(),
                {"Content-Type": "application/json; charset=utf-8"},
                b"{}",
                id="json with a charset",
            ),
            pytest.param(
                gzip.compress(json_body()), JSON | GZIP, b"{}", id="json with gzip"
            ),
            pytest.param(protobuf_body(), PROTOBUF, b"", id="protobuf"),
            pytest.param(
                gzip.compress(protobuf_body()),
                PROTOBUF | GZIP,
                b"",
                id="protobuf with gzip",
            ),
        ],
    )
    async def test_ingests_an_event(
        self,
        body: bytes,
        headers: dict[str, str],
        expected: bytes,
        client: AsyncClient,
        session: AsyncSession,
        organization: Organization,
        gateway_customer: Customer,
    ) -> None:
        response = await export(client, body, headers)

        assert response.status_code == 200
        assert response.content == expected
        assert response.headers["content-type"].startswith(
            headers["Content-Type"].partition(";")[0]
        )
        [event] = await get_events(session, organization)
        assert event.source == EventSource.user
        assert event.name == "ai_gateway_usage"
        assert event.external_id == "vercel:gen_example_1"
        assert event.external_customer_id == "customer_123"
        assert event.user_metadata == {
            "gateway": "vercel",
            "_cost": {"amount": 0.000885, "currency": "usd"},
            "_llm": {
                "vendor": "openai",
                "model": "openai/gpt-5.4-nano",
                "prompt": None,
                "response": None,
                "input_tokens": 2858,
                "uncached_input_tokens": 130,
                "cache_read_input_tokens": 2688,
                "cache_write_input_tokens": 40,
                "output_tokens": 212,
                "reasoning_output_tokens": 205,
                "total_tokens": 3070,
            },
            "feature": "chat",
            "env": "development",
        }

    @pytest.mark.auth(ORGANIZATION)
    @pytest.mark.usefixtures("trace_ingestion_enabled")
    async def test_ingests_a_redelivery_once(
        self, client: AsyncClient, session: AsyncSession, organization: Organization
    ) -> None:
        for body, headers in ((json_body(), JSON), (protobuf_body(), PROTOBUF)):
            assert (await export(client, body, headers)).status_code == 200

        assert len(await get_events(session, organization)) == 1

    @pytest.mark.auth(ORGANIZATION)
    @pytest.mark.usefixtures("trace_ingestion_enabled")
    @pytest.mark.parametrize(
        "payload",
        [
            {},
            {"resourceSpans": []},
            load("vercel/drain_test_delivery"),
            with_attributes(
                load("vercel/user_and_tags.request"),
                {"vercel.ai_gateway.user.id": None},
            ),
        ],
    )
    async def test_accepts_an_export_without_a_billable_request(
        self,
        payload: Any,
        client: AsyncClient,
        session: AsyncSession,
        organization: Organization,
    ) -> None:
        response = await export(client, json_body(payload))

        assert response.status_code == 200
        assert await get_events(session, organization) == []

    @pytest.mark.auth(ORGANIZATION)
    @pytest.mark.usefixtures("trace_ingestion_enabled")
    @pytest.mark.parametrize(
        ("body", "headers", "status_code"),
        [
            pytest.param(b"not json", JSON, 400, id="invalid json"),
            pytest.param(json_body(), JSON | GZIP, 400, id="not gzip"),
            pytest.param(
                gzip.compress(json_body())[:-10], JSON | GZIP, 400, id="cut off gzip"
            ),
            pytest.param(json_body(), {}, 415, id="no content type"),
            pytest.param(
                json_body(), {"Content-Type": "text/plain"}, 415, id="content type"
            ),
            pytest.param(
                json_body(),
                JSON | {"Content-Encoding": "br"},
                415,
                id="content encoding",
            ),
            pytest.param(
                gzip.compress(b" " * (settings.API_MAX_REQUEST_BODY_SIZE + 1)),
                JSON | GZIP,
                413,
                id="too large once decompressed",
            ),
        ],
    )
    async def test_rejects_an_invalid_export(
        self,
        body: bytes,
        headers: dict[str, str],
        status_code: int,
        client: AsyncClient,
    ) -> None:
        assert (await export(client, body, headers)).status_code == status_code

    @pytest.mark.auth(ORGANIZATION)
    @pytest.mark.usefixtures("trace_ingestion_enabled")
    async def test_asks_for_a_retry_when_ingestion_fails(
        self, client: AsyncClient, mocker: MockerFixture
    ) -> None:
        mocker.patch(
            "polar.otlp.service.event_service.ingest", side_effect=ConnectionError
        )

        assert (await export(client, json_body())).status_code == 503
