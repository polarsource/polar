"""Share a local dev server with the team over Tailscale."""

import socket
import subprocess
from typing import Annotated

import typer

from commands.docker import DOCS_PORT_BASE, WEB_PORT_BASE
from shared import DEFAULT_WEB_PORT, check_command_exists, console

INSTANCES = range(100)
WEB_PORTS = (DEFAULT_WEB_PORT, *(WEB_PORT_BASE + n for n in INSTANCES[1:]))
DOCS_PORTS = tuple(DOCS_PORT_BASE + n for n in INSTANCES)


def _listening_host(port: int) -> str | None:
    """The loopback address the server on `port` accepts connections on.

    Tailscale proxies to exactly one address, and some dev servers (mintlify)
    listen on IPv6 only, so `127.0.0.1` would answer 502.
    """
    for host in ("127.0.0.1", "::1"):
        try:
            with socket.create_connection((host, port), timeout=1):
                return host
        except OSError:
            continue
    return None


def _first_listening(ports: tuple[int, ...]) -> tuple[str, int] | None:
    for port in ports:
        host = _listening_host(port)
        if host:
            return host, port
    return None


def register(app: typer.Typer, prompt_setup: callable) -> None:
    @app.command()
    def share(
        port: Annotated[
            int | None,
            typer.Argument(help="Local port to share (default: the running web app)"),
        ] = None,
        docs: Annotated[
            bool, typer.Option("--docs", help="Share the running docs preview")
        ] = False,
        stop: Annotated[bool, typer.Option("--stop", help="Stop sharing")] = False,
    ) -> None:
        """Share a local dev server at your Tailscale address, for people on the tailnet.

        Finds the port itself: the first web app (or docs preview) that is running.
        Pass the port when several instances run.

        Examples:
          dev share          Share the running web app
          dev share --docs   Share the running docs preview
          dev share 8080     Share the server on port 8080
          dev share --stop   Stop sharing
        """
        if not check_command_exists("tailscale"):
            console.print(
                "[red]tailscale not found. Install it from https://tailscale.com/download[/red]"
            )
            raise typer.Exit(1)
        if stop:
            raise typer.Exit(
                subprocess.run(["tailscale", "serve", "--https=443", "off"]).returncode
            )
        name = "docs preview" if docs else "web app"
        ports = (port,) if port else DOCS_PORTS if docs else WEB_PORTS
        found = _first_listening(ports)
        if found is None:
            console.print(
                f"[red]Nothing is listening on port {port}.[/red]"
                if port
                else f"[red]No running {name} found. Start it, or pass its port.[/red]"
            )
            raise typer.Exit(1)
        host, port = found
        address = f"[{host}]" if ":" in host else host
        console.print(f"[dim]Sharing port {port}[/dim]")
        raise typer.Exit(
            subprocess.run(
                ["tailscale", "serve", "--bg", f"http://{address}:{port}"]
            ).returncode
        )
