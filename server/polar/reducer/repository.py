from collections.abc import Collection, Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import Select, delete, exists, func, or_, select
from sqlalchemy.orm import joinedload

from polar.kit.repository import RepositoryBase
from polar.kit.repository.base import Options
from polar.meter.repository import MeterRepository
from polar.models import Event, Meter, MeterReducer, Reducer, StagedEvent
from polar.models.reducer import ReducerKind


class ReducerRepository(RepositoryBase[Reducer]):
    model = Reducer

    async def get_meter_for_update(self, meter_id: UUID) -> Meter:
        statement = (
            select(Meter)
            .where(Meter.id == meter_id)
            .options(joinedload(Meter.organization))
            .with_for_update(of=Meter)
            .execution_options(populate_existing=True)
        )
        return (await self.session.execute(statement)).scalar_one()

    async def get_by_meter_and_kind(
        self, meter_id: UUID, kind: ReducerKind
    ) -> Reducer | None:
        statement = (
            self.get_base_statement()
            .join(MeterReducer)
            .where(MeterReducer.meter_id == meter_id, Reducer.kind == kind)
        )
        return await self.get_one_or_none(statement)

    async def get_by_meter_ids(
        self, meter_ids: Collection[UUID]
    ) -> list[tuple[UUID, Reducer]]:
        if not meter_ids:
            return []
        statement = (
            select(MeterReducer.meter_id, Reducer)
            .join(Reducer, Reducer.id == MeterReducer.reducer_id)
            .where(MeterReducer.meter_id.in_(meter_ids))
        )
        return [
            (meter_id, reducer)
            for meter_id, reducer in (await self.session.execute(statement)).all()
        ]

    async def get_meters_without_reducers(self, *, limit: int) -> Sequence[Meter]:
        """Meters missing a reducer of some kind."""
        statement = (
            select(Meter)
            .where(
                Meter.deleted_at.is_(None),
                or_(
                    *(
                        ~select(MeterReducer.meter_id)
                        .join(Reducer)
                        .where(MeterReducer.meter_id == Meter.id, Reducer.kind == kind)
                        .exists()
                        for kind in ReducerKind
                    )
                ),
            )
            .order_by(Meter.id)
            .limit(limit)
        )
        return (await self.session.scalars(statement)).all()

    async def delete_without_meters(self, *, limit: int) -> int:
        orphaned_ids = (
            select(Reducer.id)
            .where(
                ~select(MeterReducer.reducer_id)
                .join(Meter, Meter.id == MeterReducer.meter_id)
                .where(
                    MeterReducer.reducer_id == Reducer.id,
                    Meter.deleted_at.is_(None),
                )
                .exists()
            )
            .order_by(Reducer.id)
            .limit(limit)
        )
        statement = (
            delete(Reducer).where(Reducer.id.in_(orphaned_ids)).returning(Reducer.id)
        )
        return len((await self.session.scalars(statement)).all())

    def get_active_statement(self, kinds: Collection[ReducerKind]) -> Select[Reducer]:
        """Reducers of the kinds used by at least one active meter."""
        active_reducer_ids = (
            select(MeterReducer.reducer_id)
            .join(MeterReducer.meter)
            .where(MeterRepository.get_active_clause())
        )
        return self.get_base_statement().where(
            Reducer.kind.in_(kinds), Reducer.id.in_(active_reducer_ids)
        )

    async def get_active_by_id_and_kinds(
        self, id: UUID, kinds: Collection[ReducerKind], *, options: Options = ()
    ) -> Reducer | None:
        return await self.get_one_or_none(
            self.get_active_statement(kinds).where(Reducer.id == id).options(*options)
        )

    async def get_all_active_by_organization_and_kinds(
        self,
        organization_id: UUID,
        kinds: Collection[ReducerKind],
        *,
        options: Options = (),
    ) -> Sequence[Reducer]:
        """Reducers of the kinds and organization used by at least one active
        meter."""
        statement = (
            self.get_active_statement(kinds)
            .where(Reducer.organization_id == organization_id)
            .options(*options)
        )
        return await self.get_all(statement)

    async def get_active_meter_reducers_by_organization(
        self,
        organization_id: UUID,
        kinds: Collection[ReducerKind],
    ) -> list[tuple[UUID, Reducer]]:
        statement = (
            select(MeterReducer.meter_id, Reducer)
            .join(Reducer, Reducer.id == MeterReducer.reducer_id)
            .join(Meter, Meter.id == MeterReducer.meter_id)
            .where(
                Reducer.organization_id == organization_id,
                Reducer.kind.in_(kinds),
                MeterRepository.get_active_clause(),
            )
        )
        return [
            (meter_id, reducer)
            for meter_id, reducer in (await self.session.execute(statement)).all()
        ]

    async def get_all_active_versioned_by_organization(
        self, organization_id: UUID
    ) -> Sequence[Reducer]:
        """Reducers of every kind whose meter shares its external ID with another
        active version."""
        versioned_external_ids = (
            select(Meter.external_id)
            .where(
                Meter.organization_id == organization_id,
                Meter.external_id.is_not(None),
                MeterRepository.get_active_clause(),
            )
            .group_by(Meter.external_id)
            .having(func.count() > 1)
        )
        versioned_reducer_ids = (
            select(MeterReducer.reducer_id)
            .join(MeterReducer.meter)
            .where(
                Meter.external_id.in_(versioned_external_ids),
                MeterRepository.get_active_clause(),
            )
        )
        statement = self.get_active_statement(tuple(ReducerKind)).where(
            Reducer.organization_id == organization_id,
            Reducer.id.in_(versioned_reducer_ids),
        )
        return await self.get_all(statement)

    async def get_all_active_with_events(
        self, kinds: Collection[ReducerKind], start: datetime, end: datetime
    ) -> Sequence[Reducer]:
        """Reducers of the kinds used by at least one active meter, in organizations
        with events in the range, including those still in `staged_events`."""
        statement = self.get_active_statement(kinds).where(
            or_(
                *(
                    exists().where(
                        model.organization_id == Reducer.organization_id,
                        model.timestamp >= start,
                        model.timestamp < end,
                    )
                    for model in (Event, StagedEvent)
                )
            )
        )
        return await self.get_all(statement)
