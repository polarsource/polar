import ssl

import pytest
from posthog import request as posthog_request

import polar.posthog  # noqa: F401  # Applies the TLS 1.3 requirement.


@pytest.mark.parametrize(
    "session_name", ["_session", "_flags_session", "_capture_session"]
)
def test_sessions_require_tls13(session_name: str) -> None:
    session = getattr(posthog_request, session_name)
    adapter = session.get_adapter("https://us.i.posthog.com")

    pools = [adapter.poolmanager, adapter.proxy_manager_for("http://proxy.test:3128")]

    for pool in pools:
        assert pool.connection_pool_kw["ssl_minimum_version"] == ssl.TLSVersion.TLSv1_3
