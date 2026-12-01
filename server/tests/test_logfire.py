import ssl
from typing import Any

from logfire._internal.exporters.otlp import OTLPExporterHttpSession

import polar.logfire  # noqa: F401  # Applies the TLS 1.3 requirement.


def test_export_sessions_require_tls13() -> None:
    session = OTLPExporterHttpSession()
    adapter: Any = session.get_adapter("https://logfire-us.pydantic.dev")

    pools = [adapter.poolmanager, adapter.proxy_manager_for("http://proxy.test:3128")]

    for pool in pools:
        assert pool.connection_pool_kw["ssl_minimum_version"] == ssl.TLSVersion.TLSv1_3
