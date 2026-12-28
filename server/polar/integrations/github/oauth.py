import httpx
from httpx_oauth.clients.github import GitHubOAuth2

from polar.kit.http import TLS13_CONTEXT


class GitHubOAuth2TLS13(GitHubOAuth2):
    def get_httpx_client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(verify=TLS13_CONTEXT)
