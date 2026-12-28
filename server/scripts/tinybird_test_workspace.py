import subprocess
import time
import uuid
from pathlib import Path
from typing import Any

import httpx2
import typer

from polar.config import settings

cli = typer.Typer()

TINYBIRD_DIR = Path(__file__).resolve().parent.parent / "tinybird"


def get_tokens(host: str | None = None) -> dict[str, str] | None:
    host = host or settings.TINYBIRD_API_URL
    try:
        response = httpx2.get(f"{host}/tokens", timeout=2)
        if response.status_code == 200:
            return response.json()
    except httpx2.RequestError:
        pass
    return None


def request(method: str, url: str, **kwargs: Any) -> httpx2.Response:
    """Tinybird answers /tokens before its API is up, so retry past gateway errors."""
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        try:
            response = httpx2.request(method, url, **kwargs)
        except httpx2.RequestError:
            time.sleep(0.25)
            continue
        if response.status_code >= 500:
            time.sleep(0.25)
            continue
        response.raise_for_status()
        return response
    raise RuntimeError(f"Tinybird never served {url}")


def create_workspace(
    host: str, tokens: dict[str, str], workspace_name: str | None = None
) -> tuple[str, str]:
    user_token = tokens["user_token"]
    admin_token = tokens["admin_token"]
    workspace_name = workspace_name or f"test_{uuid.uuid4().hex[:8]}"

    organization_response = request(
        "GET",
        f"{host}/v1/user/workspaces",
        params={"with_organization": "true", "token": admin_token},
    )
    organization_id = organization_response.json()["organization_id"]

    ws_response = request(
        "POST",
        f"{host}/v1/workspaces",
        params={"name": workspace_name, "assign_to_organization_id": organization_id},
        headers={"Authorization": f"Bearer {user_token}"},
    )
    workspace_id = ws_response.json()["id"]

    return workspace_id, find_workspace_token(host, tokens, workspace_name)


def find_workspace_token(host: str, tokens: dict[str, str], workspace_name: str) -> str:
    response = request(
        "GET",
        f"{host}/v1/user/workspaces",
        params={"token": tokens["user_token"]},
    )
    for workspace in response.json()["workspaces"]:
        if workspace["name"] == workspace_name:
            return workspace["token"]
    raise RuntimeError(f"Tinybird workspace {workspace_name} does not exist")


def deploy_schema(host: str, workspace_token: str) -> None:
    deploy_cmd = [
        "tb",
        "--cloud",
        "--host",
        host,
        "--token",
        workspace_token,
        "deploy",
        "--wait",
    ]
    for attempt in range(3):
        result = subprocess.run(
            deploy_cmd,
            capture_output=True,
            text=True,
            cwd=TINYBIRD_DIR,
            check=False,
        )
        if result.returncode == 0:
            return
        if attempt < 2:
            time.sleep(0.5)
    raise RuntimeError(
        "Tinybird deploy failed after 3 attempts.\n"
        f"Command: {' '.join(result.args)}\n"
        f"Exit code: {result.returncode}\n"
        f"stdout:\n{result.stdout}\n"
        f"stderr:\n{result.stderr}"
    )


def wait_for_ingestion(host: str, workspace_token: str) -> None:
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        try:
            r = httpx2.post(
                f"{host}/v0/events",
                params={"name": "events_by_ingested_at", "wait": "true"},
                content="",
                headers={
                    "Authorization": f"Bearer {workspace_token}",
                    "Content-Type": "application/x-ndjson",
                },
                timeout=2,
            )
            if r.status_code != 403:
                return
        except httpx2.RequestError:
            pass
        time.sleep(0.2)


def delete_workspace(host: str, workspace_id: str, user_token: str) -> None:
    httpx2.delete(
        f"{host}/v1/workspaces/{workspace_id}",
        params={"hard_delete_confirmation": "yes"},
        headers={"Authorization": f"Bearer {user_token}"},
    )


@cli.command()
def main(
    token_file: Path | None = None,
    workspace_name: str | None = None,
    existing: bool = typer.Option(
        False, "--existing", help="Reuse the deployed workspace named --workspace-name."
    ),
) -> None:
    host = settings.TINYBIRD_API_URL
    try:
        tokens = request("GET", f"{host}/tokens", timeout=2).json()
        if existing:
            if workspace_name is None:
                raise typer.BadParameter("--existing requires --workspace-name")
            workspace_token = find_workspace_token(host, tokens, workspace_name)
        else:
            _, workspace_token = create_workspace(host, tokens, workspace_name)
            deploy_schema(host, workspace_token)
        wait_for_ingestion(host, workspace_token)

        if token_file is None:
            print(workspace_token)
        else:
            temporary_file = token_file.with_suffix(".tmp")
            temporary_file.write_text(workspace_token)
            temporary_file.replace(token_file)
    except Exception as error:
        if token_file is not None:
            token_file.with_suffix(".error").write_text(type(error).__name__)
        raise


if __name__ == "__main__":
    cli()
