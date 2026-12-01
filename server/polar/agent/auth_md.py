from collections.abc import Callable
from pathlib import Path
from string import Template

from polar.config import settings
from polar.oauth2.constants import SERVICE_DOCUMENTATION

_TEMPLATE = Template((Path(__file__).parent / "auth.md").read_text())

SANDBOX_AUTH_MD = "https://sandbox.polar.sh/auth.md"
PRODUCTION_AUTH_MD = "https://polar.sh/auth.md"

_SANDBOX_FIRST = f"""\
## Step 0: Start in the sandbox

Build and test in Polar's sandbox first. It works the same way, checkout takes test cards and no
real money moves. Follow {SANDBOX_AUTH_MD} now, including the claim, and come back here
once the human has tested the integration and wants to take real payments.

Sandbox and production share nothing: agents, organizations, products, tokens and human accounts
are separate. Coming back here means signing up again, recreating the setup and a second claim by
the human, with a Polar account. Keep the sandbox setup in a script or in the app's code, so you
can replay it here.

Skip to Step 1 only if the human asks to go straight to production, or has already tested in the
sandbox.

"""

_SANDBOX_PAYMENTS = """\
This is Polar's sandbox, for testing: checkout works right away with test cards, such as
`4242 4242 4242 4242`, and no real money moves. Right after the claim, tell the human that taking
real payments needs a production organization too: once they're done testing, you sign up for it
the same way and they claim it like this one, with a Polar account (sandbox accounts don't carry
over). See Step 6."""

_PRODUCTION_PAYMENTS = Template("""\
The organization is in test mode until the human completes Polar's account review: checkout only
accepts free products and 100% discounts, so it can't take real money. Right after the claim, tell
the human to complete the review at `${dashboard_url}/<organization slug>/finance/account`, where
they provide their business details, verify their identity and connect a payout account. Only they
can do it.""")

_GOING_LIVE = f"""\
## Step 6: Go live

When you finish testing here, remind the human that the sandbox can't take real payments and that
going live is a separate step: a new sign-up, a second claim and Polar's account review.

When the human has tested the integration and wants to take real payments, follow
{PRODUCTION_AUTH_MD} from Step 1. Sign up there, recreate the products, benefits, meters and
checkouts, and start a claim with the human's email. They claim it on polar.sh, signing in or
creating an account there.

Then switch the app to production: replace the sandbox organization access token with a
production one (Step 5 there), and change the API URL or SDK server from
`https://sandbox-api.polar.sh` to `https://api.polar.sh`.

"""


def render_auth_md(url_for: Callable[[str], str]) -> str:
    dashboard_url = settings.generate_frontend_url("/dashboard")
    is_sandbox = settings.is_sandbox()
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
        sandbox_first="" if is_sandbox else _SANDBOX_FIRST,
        payments=(
            _SANDBOX_PAYMENTS
            if is_sandbox
            else _PRODUCTION_PAYMENTS.substitute(dashboard_url=dashboard_url)
        ),
        cli_environment="POLAR_ENVIRONMENT=sandbox " if is_sandbox else "",
        going_live=_GOING_LIVE if is_sandbox else "",
        api_documentation=SERVICE_DOCUMENTATION,
    )
