import json
import uuid
from unittest.mock import AsyncMock, MagicMock

import dramatiq
import pytest
from pytest_mock import MockerFixture

from polar.auth.models import AuthSubject
from polar.benefit.grant.service import BenefitGrantService
from polar.benefit.service import benefit as benefit_service
from polar.benefit.service import (  # type: ignore[attr-defined]
    benefit_grant_service,
)
from polar.benefit.strategies import (
    BenefitPropertiesValidationError,
    BenefitServiceProtocol,
)
from polar.benefit.strategies.custom.schemas import (
    BenefitCustomCreate,
    BenefitCustomCreateProperties,
    BenefitCustomUpdate,
)
from polar.benefit.strategies.discord.schemas import BenefitDiscordUpdate
from polar.benefit.strategies.downloadables.schemas import (
    BenefitDownloadablesCreate,
    BenefitDownloadablesCreateProperties,
    BenefitDownloadablesUpdate,
)
from polar.benefit.strategies.feature_flag.schemas import BenefitFeatureFlagUpdate
from polar.benefit.strategies.github_repository.schemas import (
    BenefitGitHubRepositoryUpdate,
)
from polar.benefit.strategies.meter_credit.schemas import BenefitMeterCreditUpdate
from polar.benefit.strategies.slack_shared_channel.schemas import (
    BenefitSlackSharedChannelCreate,
    BenefitSlackSharedChannelCreateProperties,
    BenefitSlackSharedChannelUpdate,
)
from polar.exceptions import NotPermitted, PolarRequestValidationError
from polar.kit.pagination import PaginationParams
from polar.kit.schemas import Schema
from polar.kit.visibility import Visibility
from polar.models import (
    Benefit,
    Catalog,
    CatalogBenefit,
    File,
    Organization,
    SlackApp,
    User,
    UserOrganization,
)
from polar.models.benefit import BenefitType
from polar.models.catalog import CatalogStatus
from polar.postgres import AsyncSession
from polar.redis import Redis
from polar.worker import JobQueueManager
from tests.fixtures.auth import AuthSubjectFixture
from tests.fixtures.database import SaveFixture
from tests.fixtures.random_objects import create_benefit, create_meter


async def create_slack_integration(
    save_fixture: SaveFixture, organization: Organization
) -> SlackApp:
    integration = SlackApp(
        organization_id=organization.id,
        display_name="Test",
        slack_app_id="A0TESTAPPID",
        client_id="100.200",
        team_id="T1",
        team_name="Test team",
        bot_user_id="U1",
        authed_user_id="U2",
        scopes=["channels:manage"],
    )
    integration.id = SlackApp.generate_id()
    integration.client_secret_encrypted = await SlackApp.encrypt_client_secret(
        integration.id, "cs-test"
    )
    integration.signing_secret_encrypted = await SlackApp.encrypt_signing_secret(
        integration.id, "ss-test"
    )
    integration.bot_token_encrypted = await SlackApp.encrypt_bot_token(
        integration.id, "xoxb-test-token"
    )
    await save_fixture(integration)
    return integration


@pytest.fixture
def enqueue_job_mock(mocker: MockerFixture) -> AsyncMock:
    return mocker.patch("polar.benefit.service.enqueue_job")


@pytest.mark.anyio
class TestList:
    @pytest.mark.auth(AuthSubjectFixture(scopes=set()))
    async def test_user(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        benefits: list[Benefit],
        user: User,
    ) -> None:
        # then
        session.expunge_all()

        results, count = await benefit_service.list(
            session, auth_subject, pagination=PaginationParams(1, 10)
        )

        assert count == 0
        assert len(results) == 0

    @pytest.mark.auth
    async def test_user_organization(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        user: User,
        benefits: list[Benefit],
        user_organization: UserOrganization,
    ) -> None:
        # then
        session.expunge_all()

        results, count = await benefit_service.list(
            session, auth_subject, pagination=PaginationParams(1, 10)
        )

        assert count == len(benefits)
        assert len(results) == len(benefits)

    @pytest.mark.auth
    async def test_filter_type(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        save_fixture: SaveFixture,
        user: User,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        plain_benefit = await create_benefit(
            save_fixture, type=BenefitType.custom, organization=organization
        )

        # then
        session.expunge_all()

        results, count = await benefit_service.list(
            session,
            auth_subject,
            type=[BenefitType.custom],
            pagination=PaginationParams(1, 10),
        )

        assert count == 1
        assert len(results) == 1
        assert results[0].id == plain_benefit.id

    @pytest.mark.auth
    async def test_filter_organization(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        organization: Organization,
        benefits: list[Benefit],
        benefit_organization: Benefit,
        user_organization: UserOrganization,
    ) -> None:
        # then
        session.expunge_all()

        results, count = await benefit_service.list(
            session,
            auth_subject,
            organization_id=[organization.id],
            pagination=PaginationParams(1, 10),
        )

        assert count == 3
        assert len(results) == 3

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_organization(
        self,
        auth_subject: AuthSubject[Organization],
        session: AsyncSession,
        benefit_organization: Benefit,
    ) -> None:
        # then
        session.expunge_all()

        results, count = await benefit_service.list(
            session, auth_subject, pagination=PaginationParams(1, 10)
        )

        assert count == 1
        assert len(results) == 1
        assert results[0].id == benefit_organization.id

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_includes_previous_versions(
        self,
        auth_subject: AuthSubject[Organization],
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        previous = await create_benefit(
            save_fixture, organization=organization, external_id="a", is_current=False
        )
        current = await create_benefit(
            save_fixture, organization=organization, external_id="a"
        )
        session.expunge_all()

        results, _ = await benefit_service.list(
            session, auth_subject, pagination=PaginationParams(1, 10)
        )

        assert {benefit.id for benefit in results} == {previous.id, current.id}

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_catalog_filter(
        self,
        auth_subject: AuthSubject[Organization],
        session: AsyncSession,
        save_fixture: SaveFixture,
        organization: Organization,
    ) -> None:
        a1 = await create_benefit(
            save_fixture, organization=organization, external_id="a", is_current=False
        )
        a2 = await create_benefit(
            save_fixture, organization=organization, external_id="a"
        )
        a3 = await create_benefit(
            save_fixture, organization=organization, external_id="a", is_current=False
        )
        b = await create_benefit(
            save_fixture, organization=organization, external_id="b"
        )
        catalogs: dict[CatalogStatus, Catalog] = {}
        for status, a in (
            (CatalogStatus.archived, a1),
            (CatalogStatus.live, a2),
            (CatalogStatus.draft, a3),
        ):
            catalog = Catalog(organization=organization, status=status)
            await save_fixture(catalog)
            for benefit, external_id in ((a, "a"), (b, "b")):
                await save_fixture(
                    CatalogBenefit(
                        catalog=catalog, benefit=benefit, external_id=external_id
                    )
                )
            catalogs[status] = catalog
        session.expunge_all()

        async def ids(
            catalog_id: list[uuid.UUID] | None = None,
            catalog_status: list[CatalogStatus] | None = None,
        ) -> set[uuid.UUID]:
            results, _ = await benefit_service.list(
                session,
                auth_subject,
                catalog_id=catalog_id,
                catalog_status=catalog_status,
                pagination=PaginationParams(1, 10),
            )
            return {benefit.id for benefit in results}

        archived_id = catalogs[CatalogStatus.archived].id
        draft_id = catalogs[CatalogStatus.draft].id
        assert await ids() == {a1.id, a2.id, a3.id, b.id}
        assert await ids(catalog_status=[CatalogStatus.live]) == {a2.id, b.id}
        assert await ids(catalog_status=[CatalogStatus.draft]) == {a3.id, b.id}
        assert await ids(catalog_status=[CatalogStatus.archived]) == {a1.id, b.id}
        assert await ids(
            catalog_status=[CatalogStatus.draft, CatalogStatus.archived]
        ) == {a1.id, a3.id, b.id}
        assert await ids(catalog_id=[archived_id]) == {a1.id, b.id}
        assert await ids(catalog_id=[archived_id, draft_id]) == {a1.id, a3.id, b.id}
        assert await ids(
            catalog_id=[draft_id], catalog_status=[CatalogStatus.live]
        ) == {b.id}


@pytest.mark.anyio
class TestGet:
    @pytest.mark.auth
    async def test_user(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        benefit_organization: Benefit,
    ) -> None:
        # then
        session.expunge_all()

        not_existing_benefit = await benefit_service.get(
            session, auth_subject, uuid.uuid4()
        )
        assert not_existing_benefit is None

        organization_benefit = await benefit_service.get(
            session, auth_subject, benefit_organization.id
        )
        assert organization_benefit is None

    @pytest.mark.auth
    async def test_user_organization(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        benefit_organization: Benefit,
        user_organization: UserOrganization,
    ) -> None:
        # then
        session.expunge_all()

        not_existing_benefit = await benefit_service.get(
            session, auth_subject, uuid.uuid4()
        )
        assert not_existing_benefit is None

        organization_benefit = await benefit_service.get(
            session, auth_subject, benefit_organization.id
        )
        assert organization_benefit is not None
        assert organization_benefit.id == benefit_organization.id

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_organization(
        self,
        auth_subject: AuthSubject[Organization],
        session: AsyncSession,
        benefit_organization: Benefit,
    ) -> None:
        # then
        session.expunge_all()

        not_existing_benefit = await benefit_service.get(
            session, auth_subject, uuid.uuid4()
        )
        assert not_existing_benefit is None

        organization_benefit = await benefit_service.get(
            session, auth_subject, benefit_organization.id
        )
        assert organization_benefit is not None


@pytest.mark.anyio
class TestUserCreate:
    @pytest.mark.auth
    async def test_user_missing_organization(
        self, auth_subject: AuthSubject[User], session: AsyncSession, redis: Redis
    ) -> None:
        create_schema = BenefitCustomCreate(
            type=BenefitType.custom,
            description="Benefit",
            properties=BenefitCustomCreateProperties(note=None),
            organization_id=None,
        )

        # then
        session.expunge_all()

        with pytest.raises(PolarRequestValidationError):
            await benefit_service.user_create(
                session, redis, create_schema, auth_subject
            )

    @pytest.mark.auth
    async def test_user_not_existing_organization(
        self, auth_subject: AuthSubject[User], session: AsyncSession, redis: Redis
    ) -> None:
        create_schema = BenefitCustomCreate(
            type=BenefitType.custom,
            description="Benefit",
            properties=BenefitCustomCreateProperties(note=None),
            organization_id=uuid.uuid4(),
        )

        # then
        session.expunge_all()

        with pytest.raises(PolarRequestValidationError):
            await benefit_service.user_create(
                session, redis, create_schema, auth_subject
            )

    @pytest.mark.auth
    async def test_user_not_writable_organization(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        redis: Redis,
        organization: Organization,
    ) -> None:
        create_schema = BenefitCustomCreate(
            type=BenefitType.custom,
            description="Benefit",
            properties=BenefitCustomCreateProperties(note=None),
            organization_id=organization.id,
        )

        # then
        session.expunge_all()

        with pytest.raises(PolarRequestValidationError):
            await benefit_service.user_create(
                session, redis, create_schema, auth_subject
            )

    @pytest.mark.auth
    async def test_user_valid_organization(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        redis: Redis,
        user: User,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        create_schema = BenefitCustomCreate(
            type=BenefitType.custom,
            description="Benefit",
            properties=BenefitCustomCreateProperties(note=None),
            organization_id=organization.id,
        )

        # then
        session.expunge_all()

        benefit = await benefit_service.user_create(
            session, redis, create_schema, auth_subject
        )
        assert benefit.organization_id == organization.id

    @pytest.mark.auth
    async def test_slack_shared_channel_disabled_organization(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        redis: Redis,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        create_schema = BenefitSlackSharedChannelCreate(
            type=BenefitType.slack_shared_channel,
            description="Benefit",
            properties=BenefitSlackSharedChannelCreateProperties(
                slack_integration_id=uuid.uuid4(),
                channel_name_template="support-{customer_name}",
                private=True,
                welcome_message=None,
                archive_on_revoke=True,
                team_invitees=[],
            ),
            organization_id=organization.id,
        )

        session.expunge_all()

        with pytest.raises(PolarRequestValidationError):
            await benefit_service.user_create(
                session, redis, create_schema, auth_subject
            )

    @pytest.mark.auth
    async def test_slack_shared_channel_enabled_organization(
        self,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        organization.feature_settings = {
            **organization.feature_settings,
            "slack_benefit_enabled": True,
        }
        await save_fixture(organization)
        integration = await create_slack_integration(save_fixture, organization)
        create_schema = BenefitSlackSharedChannelCreate(
            type=BenefitType.slack_shared_channel,
            description="Benefit",
            properties=BenefitSlackSharedChannelCreateProperties(
                slack_integration_id=integration.id,
                channel_name_template="support-{customer_name}",
                private=True,
                welcome_message="Welcome",
                archive_on_revoke=True,
                team_invitees=[],
            ),
            organization_id=organization.id,
        )

        session.expunge_all()

        benefit = await benefit_service.user_create(
            session, redis, create_schema, auth_subject
        )

        assert benefit.organization_id == organization.id
        assert benefit.type == BenefitType.slack_shared_channel
        assert dict(benefit.properties)["slack_integration_id"] == str(integration.id)

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_organization_set_organization_id(
        self,
        auth_subject: AuthSubject[Organization],
        session: AsyncSession,
        redis: Redis,
    ) -> None:
        create_schema = BenefitCustomCreate(
            type=BenefitType.custom,
            description="Benefit",
            properties=BenefitCustomCreateProperties(note=None),
            organization_id=uuid.uuid4(),
        )

        # then
        session.expunge_all()

        with pytest.raises(PolarRequestValidationError):
            await benefit_service.user_create(
                session, redis, create_schema, auth_subject
            )

    @pytest.mark.auth
    async def test_invalid_properties(
        self,
        auth_subject: AuthSubject[User],
        mocker: MockerFixture,
        session: AsyncSession,
        redis: Redis,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        service_mock = MagicMock(spec=BenefitServiceProtocol)
        service_mock.validate_properties.side_effect = BenefitPropertiesValidationError(
            [
                {
                    "type": "property_error",
                    "msg": "The property is invalid",
                    "loc": ("key",),
                    "input": "foobar",
                }
            ]
        )
        mock = mocker.patch("polar.benefit.service.get_benefit_strategy")
        mock.return_value = service_mock

        create_schema = BenefitCustomCreate(
            type=BenefitType.custom,
            description="Benefit",
            properties=BenefitCustomCreateProperties(note=None),
            organization_id=organization.id,
        )

        # then
        session.expunge_all()

        with pytest.raises(BenefitPropertiesValidationError):
            await benefit_service.user_create(
                session, redis, create_schema, auth_subject
            )

    @pytest.mark.auth
    async def test_custom_defaults_to_public(
        self,
        mocker: MockerFixture,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        redis: Redis,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        service_mock = MagicMock(spec=BenefitServiceProtocol)
        service_mock.validate_properties.return_value = {"note": None}
        mocker.patch(
            "polar.benefit.service.get_benefit_strategy", return_value=service_mock
        )

        create_schema = BenefitCustomCreate(
            type=BenefitType.custom,
            description="Custom benefit",
            properties=BenefitCustomCreateProperties(note=None),
            organization_id=organization.id,
        )

        benefit = await benefit_service.user_create(
            session, redis, create_schema, auth_subject
        )

        assert benefit.visibility == Visibility.public

    @pytest.mark.auth
    async def test_custom_respects_private_visibility(
        self,
        mocker: MockerFixture,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        redis: Redis,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        service_mock = MagicMock(spec=BenefitServiceProtocol)
        service_mock.validate_properties.return_value = {"note": None}
        mocker.patch(
            "polar.benefit.service.get_benefit_strategy", return_value=service_mock
        )

        create_schema = BenefitCustomCreate(
            type=BenefitType.custom,
            description="Custom benefit",
            properties=BenefitCustomCreateProperties(note=None),
            organization_id=organization.id,
            visibility=Visibility.private,
        )

        benefit = await benefit_service.user_create(
            session, redis, create_schema, auth_subject
        )

        assert benefit.visibility == Visibility.private

    @pytest.mark.parametrize("visibility", [Visibility.private, Visibility.draft])
    @pytest.mark.auth
    async def test_rejects_non_public_visibility_for_non_configurable_benefit(
        self,
        visibility: Visibility,
        mocker: MockerFixture,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        redis: Redis,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        service_mock = MagicMock(spec=BenefitServiceProtocol)
        service_mock.validate_properties.return_value = {}
        mocker.patch(
            "polar.benefit.service.get_benefit_strategy", return_value=service_mock
        )

        create_schema = BenefitDownloadablesCreate(
            type=BenefitType.downloadables,
            description="Downloadables benefit",
            properties=BenefitDownloadablesCreateProperties(files=[uuid.uuid4()]),
            organization_id=organization.id,
            visibility=visibility,
        )

        with pytest.raises(PolarRequestValidationError):
            await benefit_service.user_create(
                session, redis, create_schema, auth_subject
            )

    @pytest.mark.auth
    async def test_non_configurable_benefit_defaults_to_public(
        self,
        mocker: MockerFixture,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        redis: Redis,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        service_mock = MagicMock(spec=BenefitServiceProtocol)
        service_mock.validate_properties.return_value = {}
        mocker.patch(
            "polar.benefit.service.get_benefit_strategy", return_value=service_mock
        )

        file_id = uuid.uuid4()
        service_mock.validate_properties.return_value = {
            "archived": {},
            "files": [str(file_id)],
        }

        create_schema = BenefitDownloadablesCreate(
            type=BenefitType.downloadables,
            description="Downloadables benefit",
            properties=BenefitDownloadablesCreateProperties(files=[file_id]),
            organization_id=organization.id,
        )

        benefit = await benefit_service.user_create(
            session, redis, create_schema, auth_subject
        )

        assert benefit.visibility == Visibility.public

    @pytest.mark.auth(AuthSubjectFixture(subject="organization"))
    async def test_existing_external_id(
        self,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[Organization],
        organization: Organization,
    ) -> None:
        await create_benefit(
            save_fixture, organization=organization, external_id="ext_1337"
        )

        with pytest.raises(PolarRequestValidationError) as e:
            await benefit_service.user_create(
                session,
                redis,
                BenefitCustomCreate(
                    type=BenefitType.custom,
                    description="Benefit",
                    properties=BenefitCustomCreateProperties(note=None),
                    external_id="ext_1337",
                ),
                auth_subject,
            )

        assert e.value.errors()[0]["loc"] == ("body", "external_id")


@pytest.mark.anyio
class TestUpdate:
    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_valid_description_change(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        redis: Redis,
        benefit_organization: Benefit,
        auth_subject: AuthSubject[User | Organization],
        user_organization: UserOrganization,
    ) -> None:
        enqueue_benefit_grant_updates_mock = mocker.patch.object(
            benefit_grant_service,
            "enqueue_benefit_grant_updates",
            spec=BenefitGrantService.enqueue_benefit_grant_updates,
        )

        update_schema = BenefitCustomUpdate(
            type=BenefitType.custom, description="Description update"
        )

        updated_benefit = await benefit_service.update(
            session,
            redis,
            benefit_organization,
            update_schema,
            auth_subject,
        )
        assert updated_benefit.description == "Description update"

        enqueue_benefit_grant_updates_mock.assert_awaited_once()

    @pytest.mark.auth
    async def test_slack_shared_channel_update_keeps_integration(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        organization: Organization,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
    ) -> None:
        mocker.patch.object(
            benefit_grant_service,
            "enqueue_benefit_grant_updates",
            spec=BenefitGrantService.enqueue_benefit_grant_updates,
        )
        integration = await create_slack_integration(save_fixture, organization)
        benefit = await create_benefit(
            save_fixture,
            type=BenefitType.slack_shared_channel,
            organization=organization,
            properties={
                "channel_name_template": "support-{customer_name}",
                "private": True,
                "welcome_message": None,
                "archive_on_revoke": True,
                "team_invitees": [],
                "slack_integration_id": str(integration.id),
            },
        )

        update_schema = BenefitSlackSharedChannelUpdate(
            type=BenefitType.slack_shared_channel,
            properties=BenefitSlackSharedChannelCreateProperties(
                slack_integration_id=integration.id,
                channel_name_template="vip-{customer_name}",
                private=True,
                welcome_message=None,
                archive_on_revoke=True,
                team_invitees=[],
            ),
        )

        updated_benefit = await benefit_service.update(
            session, redis, benefit, update_schema, auth_subject
        )

        properties = dict(updated_benefit.properties)
        assert properties["slack_integration_id"] == str(integration.id)
        assert properties["channel_name_template"] == "vip-{customer_name}"

    @pytest.mark.auth
    async def test_downloadables_update_without_archived_keeps_archive_flags(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        organization: Organization,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
        uploaded_logo_jpg: File,
        uploaded_logo_png: File,
    ) -> None:
        mocker.patch.object(
            benefit_grant_service,
            "enqueue_benefit_grant_updates",
            spec=BenefitGrantService.enqueue_benefit_grant_updates,
        )
        archived = {str(uploaded_logo_jpg.id): True}
        benefit = await create_benefit(
            save_fixture,
            type=BenefitType.downloadables,
            organization=organization,
            properties={"archived": archived, "files": [str(uploaded_logo_jpg.id)]},
        )

        update_schema = BenefitDownloadablesUpdate.model_validate(
            {
                "type": BenefitType.downloadables,
                "properties": {
                    "files": [str(uploaded_logo_jpg.id), str(uploaded_logo_png.id)]
                },
            }
        )

        updated_benefit = await benefit_service.update(
            session, redis, benefit, update_schema, auth_subject
        )

        assert dict(updated_benefit.properties) == {
            "archived": archived,
            "files": [str(uploaded_logo_jpg.id), str(uploaded_logo_png.id)],
        }

    @pytest.mark.auth
    async def test_downloadables_update_with_archived_replaces_archive_flags(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        organization: Organization,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
        uploaded_logo_jpg: File,
    ) -> None:
        mocker.patch.object(
            benefit_grant_service,
            "enqueue_benefit_grant_updates",
            spec=BenefitGrantService.enqueue_benefit_grant_updates,
        )
        benefit = await create_benefit(
            save_fixture,
            type=BenefitType.downloadables,
            organization=organization,
            properties={
                "archived": {str(uploaded_logo_jpg.id): True},
                "files": [str(uploaded_logo_jpg.id)],
            },
        )

        update_schema = BenefitDownloadablesUpdate(
            type=BenefitType.downloadables,
            properties=BenefitDownloadablesCreateProperties(
                archived={}, files=[uploaded_logo_jpg.id]
            ),
        )

        updated_benefit = await benefit_service.update(
            session, redis, benefit, update_schema, auth_subject
        )

        assert dict(updated_benefit.properties) == {
            "archived": {},
            "files": [str(uploaded_logo_jpg.id)],
        }

    @pytest.mark.auth
    async def test_meter_credit_update_without_prorate_keeps_prorate(
        self,
        mocker: MockerFixture,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        organization: Organization,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
    ) -> None:
        mocker.patch.object(
            benefit_grant_service,
            "enqueue_benefit_grant_updates",
            spec=BenefitGrantService.enqueue_benefit_grant_updates,
        )
        meter = await create_meter(save_fixture, organization=organization)
        benefit = await create_benefit(
            save_fixture,
            type=BenefitType.meter_credit,
            organization=organization,
            properties={
                "meter_id": str(meter.id),
                "units": 100,
                "rollover": False,
                "prorate": True,
            },
        )

        update_schema = BenefitMeterCreditUpdate.model_validate(
            {
                "type": BenefitType.meter_credit,
                "properties": {
                    "meter_id": str(meter.id),
                    "units": 200,
                    "rollover": False,
                },
            }
        )

        updated_benefit = await benefit_service.update(
            session, redis, benefit, update_schema, auth_subject
        )

        assert dict(updated_benefit.properties)["prorate"] is True

    @pytest.mark.parametrize(
        "update_schema",
        [
            BenefitDiscordUpdate,
            BenefitDownloadablesUpdate,
            BenefitGitHubRepositoryUpdate,
            BenefitSlackSharedChannelUpdate,
        ],
    )
    def test_visibility_field_absent_from_non_configurable_update_schema(
        self,
        update_schema: type[Schema],
    ) -> None:
        assert "visibility" not in update_schema.model_fields

    @pytest.mark.auth
    async def test_allows_visibility_update_for_custom_benefit(
        self,
        mocker: MockerFixture,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        redis: Redis,
        benefit_organization: Benefit,
        user_organization: UserOrganization,
    ) -> None:
        mocker.patch.object(
            benefit_grant_service,
            "enqueue_benefit_grant_updates",
            spec=BenefitGrantService.enqueue_benefit_grant_updates,
        )

        update_schema = BenefitCustomUpdate(
            type=BenefitType.custom,
            visibility=Visibility.private,
        )

        updated_benefit = await benefit_service.update(
            session, redis, benefit_organization, update_schema, auth_subject
        )

        assert updated_benefit.visibility == Visibility.private

    @pytest.mark.auth
    async def test_allows_visibility_update_for_feature_flag(
        self,
        mocker: MockerFixture,
        auth_subject: AuthSubject[User],
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        mocker.patch.object(
            benefit_grant_service,
            "enqueue_benefit_grant_updates",
            spec=BenefitGrantService.enqueue_benefit_grant_updates,
        )

        benefit = await create_benefit(
            save_fixture,
            organization=organization,
            type=BenefitType.feature_flag,
            properties={},
        )
        benefit.visibility = Visibility.private
        await save_fixture(benefit)

        update_schema = BenefitFeatureFlagUpdate(
            type=BenefitType.feature_flag,
            visibility=Visibility.public,
        )

        updated_benefit = await benefit_service.update(
            session, redis, benefit, update_schema, auth_subject
        )

        assert updated_benefit.visibility == Visibility.public

    @pytest.mark.auth
    async def test_same_external_id(
        self,
        mocker: MockerFixture,
        save_fixture: SaveFixture,
        session: AsyncSession,
        redis: Redis,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        mocker.patch.object(
            benefit_grant_service,
            "enqueue_benefit_grant_updates",
            spec=BenefitGrantService.enqueue_benefit_grant_updates,
        )
        benefit = await create_benefit(
            save_fixture, organization=organization, external_id="ext_1337"
        )

        updated_benefit = await benefit_service.update(
            session,
            redis,
            benefit,
            BenefitCustomUpdate(
                type=BenefitType.custom,
                description="Renamed",
                external_id="ext_1337",
            ),
            auth_subject,
        )

        assert updated_benefit.external_id == "ext_1337"

    @pytest.mark.auth
    async def test_external_id_cannot_be_changed(
        self,
        session: AsyncSession,
        redis: Redis,
        save_fixture: SaveFixture,
        auth_subject: AuthSubject[User],
        user_organization: UserOrganization,
        organization: Organization,
    ) -> None:
        benefit = await create_benefit(
            save_fixture, organization=organization, external_id="ext_1337"
        )

        with pytest.raises(PolarRequestValidationError) as e:
            await benefit_service.update(
                session,
                redis,
                benefit,
                BenefitCustomUpdate(type=BenefitType.custom, external_id="ext_42"),
                auth_subject,
            )

        assert e.value.errors()[0]["loc"] == ("body", "external_id")


@pytest.mark.anyio
class TestDelete:
    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_not_deletable_benefit(
        self,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        save_fixture: SaveFixture,
        organization: Organization,
        user_organization: UserOrganization,
    ) -> None:
        benefit = await create_benefit(
            save_fixture,
            type=BenefitType.custom,
            organization=organization,
            deletable=False,
        )

        with pytest.raises(NotPermitted):
            await benefit_service.delete(session, benefit, auth_subject)

    @pytest.mark.auth(
        AuthSubjectFixture(subject="user"),
        AuthSubjectFixture(subject="organization"),
    )
    async def test_valid(
        self,
        enqueue_job_mock: AsyncMock,
        session: AsyncSession,
        auth_subject: AuthSubject[User | Organization],
        benefit_organization: Benefit,
        user_organization: UserOrganization,
    ) -> None:
        updated_benefit = await benefit_service.delete(
            session, benefit_organization, auth_subject
        )

        assert updated_benefit.deleted_at is not None

        enqueue_job_mock.assert_called_once_with(
            "benefit.delete", benefit_id=benefit_organization.id
        )


@pytest.mark.anyio
class TestOutpostChanges:
    @pytest.mark.auth
    @pytest.mark.parametrize("action", ["create", "update", "delete"])
    async def test_logs_configuration_change(
        self,
        action: str,
        mocker: MockerFixture,
        enqueue_job_mock: AsyncMock,
        session: AsyncSession,
        redis: Redis,
        set_job_queue_manager_context: JobQueueManager,
        auth_subject: AuthSubject[User],
        organization: Organization,
        user_organization: UserOrganization,
        benefit_organization: Benefit,
    ) -> None:
        mocker.patch.object(
            benefit_grant_service,
            "enqueue_benefit_grant_updates",
            spec=BenefitGrantService.enqueue_benefit_grant_updates,
        )
        if action == "create":
            await benefit_service.user_create(
                session,
                redis,
                BenefitCustomCreate(
                    type=BenefitType.custom,
                    description="Benefit",
                    properties=BenefitCustomCreateProperties(note=None),
                    organization_id=organization.id,
                ),
                auth_subject,
                notify=False,
            )
        elif action == "update":
            await benefit_service.update(
                session,
                redis,
                benefit_organization,
                BenefitCustomUpdate(type=BenefitType.custom, metadata={"tier": "pro"}),
                auth_subject,
            )
        else:
            await benefit_service.delete(session, benefit_organization, auth_subject)
        await set_job_queue_manager_context.flush(dramatiq.get_broker(), redis, None)

        entries = await redis.xrange(f"outpost:changes:{organization.id}") or []

        assert [json.loads((fields or {})[b"event"]) for _, fields in entries] == [
            {"type": "configuration"}
        ]
