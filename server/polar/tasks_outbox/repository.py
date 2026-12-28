from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert

from polar.kit.repository import (
    RepositoryBase,
    RepositoryIDMixin,
)
from polar.models.task import Task, TaskDict


class TaskRepository(
    RepositoryBase[Task],
    RepositoryIDMixin[Task, UUID],
):
    model = Task

    async def insert(self, tasks: Sequence[TaskDict]) -> Sequence[UUID]:
        pending: list[TaskDict] = []
        debounced: dict[str, TaskDict] = {}
        for task in tasks:
            debounce_key = task["debounce_key"]
            if debounce_key is None:
                pending.append(task)
            elif debounce_key in debounced:
                first = debounced[debounce_key]
                deadline = first["debounce_deadline"]
                assert deadline is not None
                first["payload"] = task["payload"]
                first["eta"] = min(task["eta"], deadline)
            else:
                debounced[debounce_key] = task.copy()
        pending.extend(debounced.values())

        insert_statement = insert(Task)
        statement = insert_statement.on_conflict_do_update(
            index_elements=[Task.debounce_key],
            index_where=Task.debounce_key.is_not(None),
            set_={
                "payload": insert_statement.excluded.payload,
                "eta": func.least(
                    insert_statement.excluded.eta, Task.debounce_deadline
                ),
            },
        ).returning(Task.id)
        result = await self.session.execute(statement, pending)
        return result.scalars().all()
