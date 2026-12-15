from datetime import UTC, datetime
from decimal import Decimal

import pytest
from pytest_mock import MockerFixture

from polar.event.system import SystemEvent, build_system_event
from polar.kit.db.postgres import AsyncSession
from polar.models import Customer, Meter, Organization
from polar.models.event import EventSource
from polar.models.reducer import ReducerKind
from polar.reducer.credit_service import credit_reducer as credit_reducer_service
from polar.reducer.repository import ReducerRepository
from polar.reducer.service import REDUCER_BUCKET_SIZE
from polar.reducer.service import reducer as reducer_service
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_event

START = datetime(2026, 10, 7, 12, 0, tzinfo=UTC)


@pytest.mark.anyio
class TestSealAt:
    @pytest.mark.parametrize("reducer_billing", [False, True])
    async def test_failure_raises_only_on_reducer_billing(
        self,
        reducer_billing: bool,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
        meter: Meter,
    ) -> None:
        organization.feature_settings = {"reducer_billing_enabled": reducer_billing}
        await save_fixture(organization)
        await reducer_service.sync_meter(session, meter)
        mocker.patch(
            "polar.reducer.credit_service.buckets.seal_buckets",
            side_effect=RuntimeError,
        )

        if reducer_billing:
            with pytest.raises(RuntimeError):
                await credit_reducer_service.seal_at(
                    session, customer, meter.id, at=START
                )
        else:
            await credit_reducer_service.seal_at(session, customer, meter.id, at=START)


@pytest.mark.anyio
class TestHandleSystemEvent:
    async def test_routes_credit_and_reset_events(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        organization: Organization,
        customer: Customer,
        meter: Meter,
    ) -> None:
        await reducer_service.sync_meter(session, meter)
        credit = await ReducerRepository.from_session(session).get_by_meter_and_kind(
            meter.id, ReducerKind.credit
        )
        assert credit is not None
        enqueue_seal = mocker.patch.object(reducer_service, "enqueue_seal")
        enqueue_usage_change = mocker.patch.object(
            reducer_service, "enqueue_usage_change"
        )

        credit_event = await create_event(
            save_fixture,
            organization=organization,
            customer=customer,
            source=EventSource.system,
            name=SystemEvent.meter_credited,
            timestamp=START,
            metadata={"meter_id": str(meter.id), "units": 25, "rollover": False},
        )
        await reducer_service.handle_system_event(session, credit_event)

        totals = await credit_reducer_service.get_totals(
            session, organization.id, [(credit.id, customer.id)]
        )
        assert totals[(credit.id, customer.id)][1] == Decimal(25)

        reset_at = START + REDUCER_BUCKET_SIZE
        reset_event = build_system_event(
            SystemEvent.meter_reset,
            customer=customer,
            organization=organization,
            metadata={"meter_id": str(meter.id)},
            timestamp=reset_at,
        )
        await reducer_service.handle_system_event(session, reset_event)

        totals = await credit_reducer_service.get_totals(
            session, organization.id, [(credit.id, customer.id)]
        )
        assert totals[(credit.id, customer.id)][1] == Decimal(0)
        enqueue_seal.assert_called_once_with(customer.id, meter.id, at=reset_at)
        enqueue_usage_change.assert_called_once_with(session, customer, meter.id)
