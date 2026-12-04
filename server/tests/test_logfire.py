import ssl
from typing import Any

import pytest
from logfire._internal.exporters.otlp import OTLPExporterHttpSession
from opentelemetry import baggage, propagate
from pytest_mock import MockerFixture

from polar.logfire import (  # Also applies the TLS 1.3 requirement.
    _BaggagePropagator,
    configure_logfire,
)


def test_export_sessions_require_tls13() -> None:
    session = OTLPExporterHttpSession()
    adapter: Any = session.get_adapter("https://logfire-us.pydantic.dev")

    pools = [adapter.poolmanager, adapter.proxy_manager_for("http://proxy.test:3128")]

    for pool in pools:
        assert pool.connection_pool_kw["ssl_minimum_version"] == ssl.TLSVersion.TLSv1_3


def test_baggage_propagator_drops_sentry_transaction() -> None:
    carrier = {"baggage": "sentry-transaction=GET%20%2Fcheckout,sentry-release=1"}

    context = _BaggagePropagator().extract(carrier)

    assert baggage.get_all(context) == {"sentry-release": "1"}


def test_configure_logfire_installs_baggage_propagator(
    mocker: MockerFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(propagate, "propagator", propagate.get_global_textmap())
    mocker.patch("polar.logfire.logfire.configure")

    configure_logfire("server")

    carrier = {"baggage": "sentry-transaction=GET%20%2Fcheckout,sentry-release=1"}
    context = propagate.get_global_textmap().extract(carrier)
    assert baggage.get_all(context) == {"sentry-release": "1"}
