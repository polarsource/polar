from collections.abc import Iterator
from contextlib import contextmanager
from datetime import timedelta
from unittest.mock import MagicMock

import pytest
from pytest_mock import MockerFixture
from sqlalchemy import Connection
from sqlalchemy.orm import Session

from polar.kit.db.postgres import AsyncSession
from polar.kit.utils import utc_now
from polar.models import Customer, Product, Subscription
from polar.models.subscription import SubscriptionStatus
from polar.subscription.scheduler import (
    SubscriptionJobStore,
    SubscriptionResumeJobStore,
    SubscriptionTrialEndedJobStore,
    _next_run_time,
    _SubscriptionScheduleJobStore,
)
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_subscription


@pytest.mark.anyio
async def test_cycle_scheduler_only_selects_due_billable_subscriptions(
    session: AsyncSession,
    save_fixture: SaveFixture,
    product: Product,
    customer: Customer,
) -> None:
    now = utc_now()
    past_period_end = now - timedelta(days=1)
    future_period_end = now + timedelta(days=1)

    active_due = await create_subscription(
        save_fixture,
        product=product,
        customer=customer,
        status=SubscriptionStatus.active,
        current_period_start=past_period_end - timedelta(days=30),
        current_period_end=past_period_end,
    )
    past_due = await create_subscription(
        save_fixture,
        product=product,
        customer=customer,
        status=SubscriptionStatus.past_due,
        current_period_start=past_period_end - timedelta(days=30),
        current_period_end=past_period_end,
    )
    await create_subscription(
        save_fixture,
        product=product,
        customer=customer,
        status=SubscriptionStatus.active,
        current_period_end=future_period_end,
    )
    await create_subscription(
        save_fixture,
        product=product,
        customer=customer,
        status=SubscriptionStatus.canceled,
        current_period_start=past_period_end - timedelta(days=30),
        current_period_end=past_period_end,
    )

    statement = (
        SubscriptionJobStore.scheduling_statement()
        .where(_next_run_time() <= now)
        .with_only_columns(Subscription.id)
    )
    result = await session.execute(statement)
    assert set(result.scalars()) == {active_due.id, past_due.id}


@pytest.mark.anyio
async def test_trial_ended_scheduler_only_selects_due_trial_ended_subscriptions(
    session: AsyncSession,
    save_fixture: SaveFixture,
    product: Product,
    customer: Customer,
) -> None:
    now = utc_now()

    due = await create_subscription(
        save_fixture,
        product=product,
        customer=customer,
        status=SubscriptionStatus.trial_ended,
        ends_at=now - timedelta(hours=1),
    )
    await create_subscription(
        save_fixture,
        product=product,
        customer=customer,
        status=SubscriptionStatus.trial_ended,
        ends_at=now + timedelta(days=1),
    )
    await create_subscription(
        save_fixture,
        product=product,
        customer=customer,
        status=SubscriptionStatus.trial_ended,
        ends_at=now - timedelta(hours=1),
        scheduler_locked_at=now,
    )
    deleted = await create_subscription(
        save_fixture,
        product=product,
        customer=customer,
        status=SubscriptionStatus.trial_ended,
        ends_at=now - timedelta(hours=1),
    )
    deleted.deleted_at = now
    await save_fixture(deleted)
    await create_subscription(
        save_fixture,
        product=product,
        customer=customer,
        status=SubscriptionStatus.active,
        ends_at=now - timedelta(hours=1),
    )

    statement = (
        SubscriptionTrialEndedJobStore.scheduling_statement()
        .where(Subscription.ends_at <= now)
        .with_only_columns(Subscription.id)
    )
    result = await session.execute(statement)
    assert set(result.scalars()) == {due.id}


@pytest.mark.anyio
@pytest.mark.parametrize(
    "store_class",
    [SubscriptionJobStore, SubscriptionResumeJobStore, SubscriptionTrialEndedJobStore],
)
async def test_get_due_jobs_does_not_raise(
    store_class: type[_SubscriptionScheduleJobStore],
    mocker: MockerFixture,
) -> None:
    """``get_due_jobs`` must build and run its query without raising.

    Guards each store's instance query path — previously uncovered, since
    tests only exercised the class-level ``scheduling_statement()``.
    """
    store = store_class()
    mocker.patch.object(store, "_list_jobs_from_statement", return_value=[])

    jobs = store.get_due_jobs(utc_now())

    assert jobs == []


@pytest.mark.anyio
async def test_get_due_jobs_reports_failures_to_sentry(
    mocker: MockerFixture,
) -> None:
    """A failing query is captured to Sentry and re-raised, so a broken store
    can't degrade silently behind APScheduler's warn-and-retry."""
    store = SubscriptionJobStore()
    error = RuntimeError("query failed")
    mocker.patch.object(store, "scheduling_statement", side_effect=error)
    capture_exception = mocker.patch(
        "polar.subscription.scheduler.sentry_sdk.capture_exception"
    )

    with pytest.raises(RuntimeError):
        store.get_due_jobs(utc_now())

    capture_exception.assert_called_once_with(error)


@pytest.mark.anyio
@pytest.mark.parametrize(
    "store_class",
    [SubscriptionJobStore, SubscriptionResumeJobStore, SubscriptionTrialEndedJobStore],
)
class TestRemoveJob:
    @pytest.fixture
    def send(self, mocker: MockerFixture) -> MagicMock:
        get_broker = mocker.patch("polar.subscription.scheduler.dramatiq.get_broker")
        send: MagicMock = get_broker.return_value.get_actor.return_value.send
        return send

    @pytest.fixture
    async def subscription(
        self, save_fixture: SaveFixture, product: Product, customer: Customer
    ) -> Subscription:
        return await create_subscription(
            save_fixture, product=product, customer=customer
        )

    async def _remove_job(
        self,
        session: AsyncSession,
        store_class: type[_SubscriptionScheduleJobStore],
        subscription: Subscription,
    ) -> None:
        job_id = f"{store_class.job_id_prefix}:{subscription.id}"

        def run(sync_session: Session) -> None:
            @contextmanager
            def begin() -> Iterator[Connection]:
                connection = sync_session.connection()
                with connection.begin_nested():
                    yield connection

            store = store_class()
            store.engine = MagicMock(begin=begin)
            store.remove_job(job_id)

        await session.run_sync(run)
        await session.refresh(subscription)

    async def test_claims_and_sends_once(
        self,
        store_class: type[_SubscriptionScheduleJobStore],
        send: MagicMock,
        session: AsyncSession,
        subscription: Subscription,
    ) -> None:
        await self._remove_job(session, store_class, subscription)
        await self._remove_job(session, store_class, subscription)

        send.assert_called_once_with(subscription_id=str(subscription.id))
        assert subscription.scheduler_locked_at is not None

    async def test_failed_send_leaves_subscription_claimable(
        self,
        store_class: type[_SubscriptionScheduleJobStore],
        send: MagicMock,
        session: AsyncSession,
        subscription: Subscription,
    ) -> None:
        send.side_effect = [ConnectionError(), None]

        with pytest.raises(ConnectionError):
            await self._remove_job(session, store_class, subscription)
        await session.refresh(subscription)
        assert subscription.scheduler_locked_at is None

        await self._remove_job(session, store_class, subscription)
        assert send.call_count == 2
        assert subscription.scheduler_locked_at is not None
