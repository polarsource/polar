import json

import httpx2
import pytest

from polar.integrations.slack.client import (
    BASE_URL,
    SlackClient,
    SlackClientResponseError,
)


@pytest.mark.anyio
class TestConversationsInviteShared:
    async def test_sends_single_email_array_payload(self) -> None:
        requests: list[httpx2.Request] = []

        async def handler(request: httpx2.Request) -> httpx2.Response:
            requests.append(request)
            return httpx2.Response(200, json={"ok": True})

        slack_client = SlackClient()
        await slack_client.client.aclose()
        slack_client.client = httpx2.AsyncClient(
            base_url=BASE_URL,
            transport=httpx2.MockTransport(handler),
        )

        try:
            response = await slack_client.conversations_invite_shared(
                bot_token="xoxb-test-token",
                channel="C123",
                email="user@example.com",
            )
        finally:
            await slack_client.aclose()

        assert response == {"ok": True}
        assert len(requests) == 1

        request = requests[0]
        assert request.url.path == "/api/conversations.inviteShared"
        assert request.headers["Authorization"] == "Bearer xoxb-test-token"
        assert json.loads(request.content) == {
            "channel": "C123",
            "emails": ["user@example.com"],
            "external_limited": True,
        }


def _mock_slack_client(response_json: dict[str, object]) -> SlackClient:
    async def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json=response_json)

    slack_client = SlackClient()
    slack_client.client = httpx2.AsyncClient(
        base_url=BASE_URL, transport=httpx2.MockTransport(handler)
    )
    return slack_client


@pytest.mark.anyio
class TestReactionsAdd:
    @pytest.mark.parametrize(
        "response_json",
        [{"ok": True}, {"ok": False, "error": "already_reacted"}],
    )
    async def test_succeeds(self, response_json: dict[str, object]) -> None:
        slack_client = _mock_slack_client(response_json)
        try:
            response = await slack_client.reactions_add(
                bot_token="xoxb-test-token",
                channel="C123",
                timestamp="1.1",
                name="white_check_mark",
            )
        finally:
            await slack_client.aclose()

        assert response == response_json

    async def test_raises_on_other_errors(self) -> None:
        slack_client = _mock_slack_client({"ok": False, "error": "missing_scope"})
        try:
            with pytest.raises(SlackClientResponseError):
                await slack_client.reactions_add(
                    bot_token="xoxb-test-token",
                    channel="C123",
                    timestamp="1.1",
                    name="white_check_mark",
                )
        finally:
            await slack_client.aclose()
