from datetime import timedelta

import pytest
import typer

from polar.kit.utils import utc_now
from polar.member_session.service import member_session as member_session_service
from polar.models import Customer, Member, MemberRole, Organization
from polar.postgres import AsyncSession
from scripts.repair_customer_owners import Target, repair
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_member


@pytest.mark.anyio
class TestRepairCustomerOwners:
    async def test_preview_execute_and_repeat(
        self,
        session: AsyncSession,
        customer: Customer,
        customer_second: Customer,
        member_owner: Member,
        organization: Organization,
        save_fixture: SaveFixture,
    ) -> None:
        second_owner = await create_member(
            save_fixture,
            customer=customer_second,
            organization=organization,
            role=MemberRole.owner,
        )
        _, old_session = await member_session_service.create_member_session(
            session, member_owner
        )
        targets = []
        for owner in (member_owner, second_owner):
            owner.deleted_at = utc_now()
            targets.append(
                Target.parse(
                    f"{owner.customer_id},{owner.id},{owner.deleted_at.isoformat()}"
                )
            )
        await session.flush()

        assert await repair(session, targets, execute=False) == 2
        assert member_owner.is_deleted
        assert second_owner.is_deleted
        assert not old_session.is_deleted

        assert await repair(session, targets, execute=True) == 2
        await session.flush()
        await session.refresh(old_session)
        assert old_session.is_deleted
        assert customer.owner == member_owner
        assert customer_second.owner == second_owner

        _, new_session = await member_session_service.create_member_session(
            session, member_owner
        )
        assert await repair(session, targets, execute=True) == 0
        await session.refresh(new_session)
        assert not new_session.is_deleted

    async def test_stale_second_target_prevents_both_repairs(
        self,
        session: AsyncSession,
        customer: Customer,
        customer_second: Customer,
        member_owner: Member,
        organization: Organization,
        save_fixture: SaveFixture,
    ) -> None:
        second_owner = await create_member(
            save_fixture,
            customer=customer_second,
            organization=organization,
            role=MemberRole.owner,
        )
        deleted_at = utc_now()
        member_owner.deleted_at = second_owner.deleted_at = deleted_at
        await session.flush()
        targets = [
            Target(customer.id, member_owner.id, deleted_at),
            Target(
                customer_second.id, second_owner.id, deleted_at - timedelta(seconds=1)
            ),
        ]

        with pytest.raises(typer.BadParameter):
            await repair(session, targets, execute=True)
        assert member_owner.is_deleted
        assert second_owner.is_deleted

    @pytest.mark.parametrize(
        "reason",
        ["deleted_organization", "email_changed", "other_member", "another_owner"],
    )
    async def test_ineligible(
        self,
        reason: str,
        session: AsyncSession,
        customer: Customer,
        member_owner: Member,
        organization: Organization,
        save_fixture: SaveFixture,
    ) -> None:
        deleted_at = utc_now()
        member_owner.deleted_at = deleted_at
        if reason == "deleted_organization":
            organization.deleted_at = deleted_at
        elif reason == "email_changed":
            customer.email = "changed@example.com"
        else:
            other = await create_member(
                save_fixture,
                customer=customer,
                organization=organization,
                email="other@example.com",
            )
            if reason == "another_owner":
                other.role = MemberRole.owner
                other.deleted_at = deleted_at
        await session.flush()
        target = Target(customer.id, member_owner.id, deleted_at)

        with pytest.raises(typer.BadParameter):
            await repair(session, [target], execute=True)
        assert member_owner.is_deleted
