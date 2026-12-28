"""Share a local dev server with the team over Tailscale."""

import re
import socket
import subprocess
import urllib.error
import urllib.request
from typing import Annotated

import typer
from rich.markup import escape
from rich.panel import Panel
from rich.table import Table

from commands.docker import DOCS_PORT_BASE, WEB_PORT_BASE
from shared import (
    DEFAULT_WEB_PORT,
    check_command_exists,
    console,
    gradient_title,
    step_failed,
    step_status,
)

TAILSCALE_TIMEOUT = 20

INSTANCES = range(100)
WEB_PORTS = (DEFAULT_WEB_PORT, *(WEB_PORT_BASE + n for n in INSTANCES[1:]))
DOCS_PORTS = tuple(DOCS_PORT_BASE + n for n in INSTANCES)
MINTLIFY_PORTS = tuple(range(DEFAULT_WEB_PORT, DEFAULT_WEB_PORT + 10))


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


def _url(host: str, port: int) -> str:
    return f"http://{f'[{host}]' if ':' in host else host}:{port}"


def _is_docs(host: str, port: int) -> bool:
    """Whether the server is mintlify, which names itself in a response header.

    Plain `pnpm dev` in docs/ starts it on the web app's port, 3000, or the
    next free one, so the port alone does not tell the two apart.
    """
    request = urllib.request.Request(_url(host, port), method="HEAD")
    try:
        with urllib.request.urlopen(request, timeout=3) as response:
            headers = response.headers
    except urllib.error.HTTPError as error:
        headers = error.headers
    except OSError:
        return False
    return "x-mintlify-client-version" in headers


def _find(docs: bool) -> tuple[str, int] | None:
    for port in (*DOCS_PORTS, *MINTLIFY_PORTS) if docs else WEB_PORTS:
        host = _listening_host(port)
        if host and (port in DOCS_PORTS or _is_docs(host, port) == docs):
            return host, port
    return None


def _tailscale(*args: str) -> tuple[bool, str]:
    """Run tailscale quietly. It waits for a browser when Serve is not enabled
    on the tailnet, so a timeout hands its instructions back instead of hanging."""
    try:
        result = subprocess.run(
            ["tailscale", *args],
            capture_output=True,
            text=True,
            timeout=TAILSCALE_TIMEOUT,
        )
    except subprocess.TimeoutExpired as waiting:
        output = waiting.stdout or ""
        return False, output if isinstance(output, str) else output.decode()
    return result.returncode == 0, result.stdout + result.stderr


def _fail(message: str, detail: str = "", *hints: str) -> None:
    console.print()
    step_failed(message, detail, hints=hints)
    console.print()
    raise typer.Exit(1)


def _tailscale_failed(output: str) -> None:
    _fail(
        "Tailscale could not share the port",
        escape(output.strip()),
        "Check that Tailscale is running and signed in: [bold]tailscale status[/bold]",
    )


NOT_RUNNING = {
    "web app": (
        f"looked at port {DEFAULT_WEB_PORT} and {WEB_PORTS[1]}-{WEB_PORTS[-1]}",
        "Start it: [bold]dev web[/bold], or [bold]dev docker up[/bold] with Docker",
    ),
    "docs preview": (
        f"looked at ports {DOCS_PORTS[0]}-{DOCS_PORTS[-1]} "
        f"and {MINTLIFY_PORTS[0]}-{MINTLIFY_PORTS[-1]}",
        "Start it: [bold]cd docs && pnpm dev[/bold]",
    ),
}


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
            _fail(
                "Tailscale is not installed",
                "",
                "Install it: https://tailscale.com/download",
                "Then sign in: [bold]tailscale up[/bold]",
            )
        if stop:
            ok, output = _tailscale("serve", "--https=443", "off")
            if not ok:
                _tailscale_failed(output)
            step_status(True, "Stopped sharing")
            return
        name = "docs preview" if docs else "web app"
        if port:
            host = _listening_host(port)
            found = (host, port) if host else None
        else:
            found = _find(docs)
        if found is None and port:
            _fail(
                f"Nothing is listening on port {port}",
                "",
                f"Start the server on that port, then run [bold]dev share {port}[/bold] again",
            )
        if found is None:
            looked, start = NOT_RUNNING[name]
            _fail(
                f"No {name} is running",
                looked,
                start,
                "Or share any port: [bold]dev share <port>[/bold]",
            )
        shared = f"port {port}" if port else name
        host, port = found
        ok, output = _tailscale("serve", "--bg", _url(host, port))
        link = re.search(r"https://\S+", output)
        if not ok or link is None:
            _tailscale_failed(output)
        rows = Table(show_header=False, box=None, padding=(0, 2))
        rows.add_column(style="dim")
        rows.add_column()
        rows.add_row("Link", f"[bold cyan]{link.group()}[/bold cyan]")
        rows.add_row("Local", f"http://{'localhost' if ':' in host else host}:{port}")
        rows.add_row("Stop", "[bold]dev share --stop[/bold]")
        console.print()
        console.print(
            Panel(
                rows,
                title=gradient_title(f"Sharing {shared}"),
                subtitle="[dim]tailnet only[/dim]",
                subtitle_align="right",
                border_style="blue",
                padding=(1, 2),
                expand=False,
            )
        )
        console.print()
