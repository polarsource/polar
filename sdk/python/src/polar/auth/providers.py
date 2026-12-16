import os
import typing
import uuid

import httpx2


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
            self._client = boto3.client("sts")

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
