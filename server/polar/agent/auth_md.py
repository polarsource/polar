from collections.abc import Callable
from pathlib import Path
from string import Template

from polar.config import settings
from polar.oauth2.constants import SERVICE_DOCUMENTATION

_TEMPLATE = Template((Path(__file__).parent / "auth.md").read_text())

_SANDBOX_PAYMENTS = """\
This is Polar's sandbox, for testing: checkout works right away with test cards, such as
`4242 4242 4242 4242`, and no real money moves."""

_PRODUCTION_PAYMENTS = Template("""\
The organization is in test mode until the human completes Polar's account review: checkout only
accepts free products and 100% discounts, so it can't take real money. Right after the claim, tell
the human to complete the review at `${dashboard_url}/<organization slug>/finance/account`, where
they provide their business details, verify their identity and connect a payout account. Only they
can do it.""")


def render_auth_md(url_for: Callable[[str], str]) -> str:
    dashboard_url = settings.generate_frontend_url("/dashboard")
    payments = (
        _SANDBOX_PAYMENTS
        if settings.is_sandbox()
        else _PRODUCTION_PAYMENTS.substitute(dashboard_url=dashboard_url)
    )
    identity_endpoint = url_for("agent:create_identity")
    api_url = identity_endpoint.removesuffix("/agent/identity")
    return _TEMPLATE.substitute(
        protected_resource_metadata=url_for("well_known.oauth_protected_resource"),
        authorization_server_metadata=url_for("well_known.oauth_authorization_server"),
        identity_endpoint=identity_endpoint,
        claim_endpoint=url_for("agent:start_claim"),
        token_endpoint=url_for("oauth2:request_token"),
        organizations_endpoint=f"{api_url}/organizations/",
        revocation_endpoint=url_for("oauth2:revoke_token"),
        dashboard_url=dashboard_url,
        payments=payments,
        api_documentation=SERVICE_DOCUMENTATION,
    )
