import os
import re
import typing
import uuid

import httpx2

from {{ module_name }}._errors import PolarError


class PolarCLI:
    def __call__(self, audience: str) -> str:
        import subprocess

        match audience:
            case "https://api.polar.sh":
                flag = "--production"
            case "https://sandbox-api.polar.sh":
                flag = "--sandbox"
            case "http://127.0.0.1:8000":
                flag = "--local"
            case _:
                raise ValueError(
                    "The Polar CLI requires the production, sandbox or local API"
                )

        env = os.environ.copy()
        env.pop("POLAR_API_URL", None)
        env.pop("POLAR_ACCESS_TOKEN", None)
        try:
            result = subprocess.run(
                ["polar", "auth", "identity-token", flag],
                check=False,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                env=env,
                timeout=5,
            )
        except subprocess.TimeoutExpired:
            raise PolarError(
                "Polar CLI timed out. Check your keychain and retry."
            ) from None
        except OSError:
            raise PolarError(
                "Install the Polar CLI and ensure polar is on PATH."
            ) from None

        if result.returncode:
            raise PolarError(
                f"Update the Polar CLI and run polar auth login {flag} --new-session."
            )
        token = result.stdout.strip()
        if not re.fullmatch(rb"[\w-]+\.[\w-]+\.[\w-]+", token):
            raise PolarError(
                "Polar CLI returned no valid ID token. Update the Polar CLI."
            )
        return token.decode("ascii")


class AWS:
    def __init__(self, client: typing.Any = None) -> None:
        self._client = client

    def __call__(self, audience: str) -> str:
        if self._client is None:
            try:
                import boto3
            except ImportError as e:
                raise ImportError(
                    "Install polar-sdk[aws] to use AWS workload identity"
                ) from e
            session = boto3.DEFAULT_SESSION or boto3.Session()
            region = session.region_name or os.getenv("AWS_REGION") or "us-east-1"
            self._client = session.client("sts", region_name=region)

        return self._client.get_web_identity_token(
            Audience=[audience], SigningAlgorithm="RS256"
        )["WebIdentityToken"]


class GitHubActions:
    def __call__(self, audience: str) -> str:
        url = os.getenv("ACTIONS_ID_TOKEN_REQUEST_URL")
        token = os.getenv("ACTIONS_ID_TOKEN_REQUEST_TOKEN")
        if not url or not token:
            raise RuntimeError("GitHub Actions requires the id-token: write permission")

        response = httpx2.get(
            httpx2.URL(url).copy_set_param("audience", audience),
            headers={"Authorization": f"Bearer {token}"},
        )
        response.raise_for_status()
        return response.json()["value"]


class GCP:
    def __call__(self, audience: str) -> str:
        try:
            from google.auth.transport.requests import Request
            from google.oauth2.id_token import fetch_id_token
        except ImportError as e:
            raise ImportError(
                "Install polar-sdk[gcp] to use Google Cloud workload identity"
            ) from e

        return fetch_id_token(Request(), audience)


class Vercel:
    def __call__(self, audience: str) -> str:
        try:
            from vercel.oidc import get_vercel_oidc_token
        except ImportError as e:
            raise ImportError(
                "Install polar-sdk[vercel] to use Vercel workload identity"
            ) from e

        response = httpx2.post(
            "https://oidc.vercel.com/~token",
            json={
                "token": get_vercel_oidc_token(),
                "aud": audience,
                "jti": str(uuid.uuid4()),
            },
        )
        response.raise_for_status()
        return response.json()["token"]
