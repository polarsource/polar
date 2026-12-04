from datetime import timedelta

import pytest
from sqlalchemy import select

from polar.kit.utils import utc_now
from polar.models.task import Task, TaskDict
from polar.postgres import AsyncSession
from polar.tasks_outbox.repository import TaskRepository


@pytest.fixture
def task() -> TaskDict:
    now = utc_now()
    return {
        "actor": "customer_meter.update_customer",
        "created_at": now,
        "payload": {"args": ["customer"], "kwargs": {}},
        "queue_name": "default",
        "eta": now,
        "debounce_key": None,
    }


@pytest.mark.anyio
class TestInsert:
    async def test_inserts_each_task_without_a_debounce_key(
        self, session: AsyncSession, task: TaskDict
    ) -> None:
        repository = TaskRepository.from_session(session)

        ids = await repository.insert([task, task])

        stored = (await session.scalars(select(Task))).all()
        assert len(stored) == len(set(ids)) == 2
        assert {row.id for row in stored} == set(ids)
        assert all(row.actor == task["actor"] for row in stored)
        assert all(row.payload == task["payload"] for row in stored)

    async def test_keeps_the_last_task_with_the_same_key_in_one_batch(
        self, session: AsyncSession, task: TaskDict
    ) -> None:
        repository = TaskRepository.from_session(session)
        first: TaskDict = {**task, "debounce_key": "customer"}
        last: TaskDict = {**first, "payload": {"args": ["latest"], "kwargs": {}}}

        ids = await repository.insert([first, last])

        stored = (await session.scalars(select(Task))).one()
        assert list(ids) == [stored.id]
        assert stored.debounce_key == "customer"
        assert stored.payload == last["payload"]

    async def test_updates_an_existing_task_with_the_same_key(
        self, session: AsyncSession, task: TaskDict
    ) -> None:
        repository = TaskRepository.from_session(session)
        first: TaskDict = {**task, "debounce_key": "customer"}
        updated: TaskDict = {
            **first,
            "created_at": first["created_at"] + timedelta(seconds=1),
            "payload": {"args": ["updated"], "kwargs": {}},
            "eta": first["eta"] + timedelta(seconds=1),
        }

        (task_id,) = await repository.insert([first])
        ids = await repository.insert([updated])

        stored = (await session.scalars(select(Task))).one()
        assert list(ids) == [stored.id] == [task_id]
        assert stored.created_at == updated["created_at"]
        assert stored.payload == updated["payload"]
        assert stored.eta == updated["eta"]
