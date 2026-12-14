from collections.abc import AsyncGenerator

import httpx2
import pytest

from polar.backoffice.app import app as backoffice_app
from polar.backoffice.dependencies import get_admin
from polar.models import BackofficeUser, Feedback, Organization, User
from polar.models.backoffice_user_session import BackofficeUserSession
from polar.models.feedback import FeedbackStatus, FeedbackType
from polar.postgres import AsyncSession, get_db_read_session, get_db_session
from tests.fixtures.database import SaveFixture


@pytest.fixture
async def backoffice_client(
    session: AsyncSession, backoffice_user_session: BackofficeUserSession
) -> AsyncGenerator[httpx2.AsyncClient]:
    backoffice_app.dependency_overrides[get_db_session] = lambda: session
    backoffice_app.dependency_overrides[get_db_read_session] = lambda: session
    backoffice_app.dependency_overrides[get_admin] = lambda: backoffice_user_session
    try:
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=backoffice_app),
            base_url="http://test",
        ) as client:
            yield client
    finally:
        backoffice_app.dependency_overrides.pop(get_db_session, None)
        backoffice_app.dependency_overrides.pop(get_db_read_session, None)
        backoffice_app.dependency_overrides.pop(get_admin, None)


@pytest.mark.anyio
class TestUpdateNote:
    async def test_shows_the_note_with_its_author_and_triages(
        self,
        backoffice_client: httpx2.AsyncClient,
        save_fixture: SaveFixture,
        user: User,
        organization: Organization,
        backoffice_user: BackofficeUser,
    ) -> None:
        feedback = Feedback(
            type=FeedbackType.bug,
            message="A sufficiently long feedback message for testing.",
            client_context={},
            internal_note="Earlier note",
            user=user,
            organization=organization,
        )
        await save_fixture(feedback)

        response = await backoffice_client.post(
            f"/feedbacks/{feedback.id}/note",
            data={
                "internal_note": "Tracked in https://example.com/issues/1.",
                "action": "save_and_triage",
            },
        )
        assert response.status_code == 307
        assert feedback.status == FeedbackStatus.triaged

        page = await backoffice_client.get(f"/feedbacks/{feedback.id}")
        assert backoffice_user.email in page.text
        assert 'href="https://example.com/issues/1"' in page.text
        assert "Earlier note" in page.text
