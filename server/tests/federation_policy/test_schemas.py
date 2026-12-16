import pytest
from pydantic import ValidationError

from polar.config import Environment, settings
from polar.federation_policy.schemas import (
    FederationPolicyCreate,
    FederationPolicyUpdate,
)


def test_local_cli_issuer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "ENV", Environment.development)
    monkeypatch.setattr(settings, "BASE_URL", "http://127.0.0.1:8000")

    policy = FederationPolicyCreate.model_validate(
        {"issuer": settings.BASE_URL, "subject": "user", "scopes": ["orders:read"]}
    )
    assert policy.issuer == policy.audience == settings.BASE_URL
    update = FederationPolicyUpdate(issuer=f" {settings.BASE_URL} ")
    assert update.issuer == settings.BASE_URL

    with pytest.raises(ValidationError):
        FederationPolicyUpdate(issuer="http://127.0.0.1:8001")


@pytest.mark.parametrize("env", [Environment.sandbox, Environment.production])
def test_http_issuer_rejected(
    env: Environment, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "ENV", env)
    monkeypatch.setattr(settings, "BASE_URL", "http://127.0.0.1:8000")

    with pytest.raises(ValidationError):
        FederationPolicyUpdate(issuer=settings.BASE_URL)
