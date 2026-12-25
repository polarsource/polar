"""Shared utilities and context for the Polar Development CLI."""

import json
import os
import pty
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass, field
from difflib import get_close_matches
from pathlib import Path

from dotenv import dotenv_values
from rich.console import Console, Group
from rich.live import Live
from rich.markup import escape
from rich.padding import Padding
from rich.panel import Panel
from rich.spinner import Spinner
from rich.table import Table
from rich.text import Text
from typer.core import TyperGroup

from secrets_io import SECRETS_FILE, read_secrets, update_secrets

GRADIENT_START = (0x22, 0xD3, 0xEE)
GRADIENT_END = (0x4F, 0x7C, 0xFF)


def gradient(
    word: str,
    start: tuple[int, int, int] = GRADIENT_START,
    end: tuple[int, int, int] = GRADIENT_END,
) -> Text:
    """Bold `word` with a per-letter color gradient from start→end (RGB)."""
    text = Text()
    last = max(len(word) - 1, 1)
    for i, char in enumerate(word):
        f = i / last
        r, g, b = (round(s + (e - s) * f) for s, e in zip(start, end))
        text.append(char, style=f"bold #{r:02x}{g:02x}{b:02x}")
    return text


def gradient_title(text: str) -> Text:
    """A panel title in the shared cyan→blue gradient."""
    return gradient(text)

__all__ = ["SECRETS_FILE", "read_secrets", "update_secrets"]

recent_error_messages: deque[str] = deque(maxlen=5)
last_failed_command: dict[str, str] = {}


ERROR_STYLE_TAG = re.compile(r"\[[^\]/]*\b(?:red|yellow)\b[^\]]*\]")


def _record_error_message(markup: str) -> None:
    recent_error_messages.append(Text.from_markup(markup).plain.strip())


class RecordingConsole(Console):
    def print(self, *objects, **kwargs) -> None:
        for printed in objects:
            if isinstance(printed, str) and ERROR_STYLE_TAG.search(printed):
                _record_error_message(printed)
        super().print(*objects, **kwargs)


console = RecordingConsole()
ROOT_DIR = Path(__file__).parent.parent.parent.resolve()
SERVER_DIR = ROOT_DIR / "server"
CLIENTS_DIR = ROOT_DIR / "clients"
DEFAULT_API_PORT = 8000
DEFAULT_WEB_PORT = 3000
DEFAULT_DB_PORT = 5432
DEFAULT_REDIS_PORT = 6379
DEFAULT_MINIO_PORT = 9000
DEFAULT_TINYBIRD_PORT = 7181


def local_redis_db() -> int:
    config = dotenv_values(ROOT_DIR / ".env") | dotenv_values(SERVER_DIR / ".env")
    return int(os.environ.get("POLAR_REDIS_DB") or config.get("POLAR_REDIS_DB") or "0")


@dataclass
class Context:
    """Shared context passed to each step."""

    clean: bool = False
    skip_integrations: bool = False
    database_name: str | None = None
    state: dict = field(default_factory=dict)
    failure_reason: str | None = None


last_command_interrupted = False


def reset_failure_details() -> None:
    global last_command_interrupted
    last_command_interrupted = False
    recent_error_messages.clear()
    last_failed_command.clear()


def failure_details() -> dict[str, str]:
    details = dict(last_failed_command)
    if recent_error_messages:
        details["error_messages"] = "\n".join(recent_error_messages)
    return details


def _record_failed_command(cmd: list[str], outcome: str, output: str = "") -> None:
    last_failed_command.update(
        failed_command=" ".join(str(part) for part in cmd),
        failed_command_outcome=outcome,
        failed_command_output=output,
    )


def _record_exit(result: subprocess.CompletedProcess) -> subprocess.CompletedProcess:
    if result.returncode != 0:
        output = "\n".join(part for part in (result.stdout, result.stderr) if part)
        _record_failed_command(result.args, f"exit {result.returncode}", output)
    return result


COMMAND_SYNONYMS = {
    "migrate": "db migrate",
    "doctor": "status",
    "db downgrade": "db rollback",
    "pu": "up",
    "server": "api",
}


def _command_paths(group, prefix: str = ""):
    for name, command in group.commands.items():
        if command.hidden:
            continue
        path = f"{prefix} {name}".strip()
        yield path, command
        if hasattr(command, "commands"):
            yield from _command_paths(command, path)


def _command_names(ctx) -> list[str]:
    names = []
    while ctx.parent is not None:
        names.insert(0, ctx.info_name)
        ctx = ctx.parent
    return names


def _suggestion_table(rows: list[tuple[str, str]]) -> Table:
    table = Table(show_header=False, box=None, padding=(0, 3), pad_edge=False)
    table.add_column(style="bold cyan", no_wrap=True)
    table.add_column(style="dim")
    for name, description in rows:
        table.add_row(escape(name), escape(description))
    return table


def _print_mistake(title: str, body, hint: str | None) -> None:
    _record_error_message(title)
    Console(stderr=True, highlight=False).print(
        "",
        Panel(
            Padding(body, (1, 2)),
            title=title,
            title_align="left",
            subtitle=hint,
            subtitle_align="right",
            border_style="red",
            expand=False,
        ),
        "",
        sep="\n",
    )


def _options(ctx) -> dict[str, str]:
    options = {}
    for param in ctx.command.get_params(ctx):
        if getattr(param, "param_type_name", None) != "option":
            continue
        for name in [*param.opts, *param.secondary_opts]:
            options[name] = (param.help or "").strip().splitlines()[0] if param.help else ""
    return options


def _report_unknown_option(ctx, option: str) -> None:
    tried = next(
        (arg for arg in sys.argv[1:] if arg.startswith(option) and not arg.startswith("--") and arg != option),
        option,
    ).split("=", 1)[0]
    command = " ".join(["dev", *_command_names(ctx)])
    hint = f"[dim]{escape(command)} --help shows all options[/dim]"
    title = f"[red]✗ No such option[/red] [bold yellow]{escape(tried)}[/bold yellow] [red]for[/red] [bold]{escape(command)}[/bold]"

    owner = ctx.parent
    while owner is not None and owner.parent is not None:
        if option in _options(owner):
            group = " ".join(["dev", *_command_names(owner)])
            subcommand = ctx.info_name
            body = (
                f"[bold cyan]{escape(option)}[/bold cyan] belongs to [bold]{escape(group)}[/bold], "
                f"so it goes before [bold]{escape(subcommand)}[/bold]:\n\n"
                f"  [bold cyan]{escape(group)} {escape(option)} … {escape(subcommand)}[/bold cyan]"
            )
            _print_mistake(title, body, hint)
            ctx.exit(2)
        owner = owner.parent

    options = _options(ctx)
    by_name: dict[str, list[str]] = {}
    for name in options:
        by_name.setdefault(name.lstrip("-"), []).append(name)
    matches = [name for match in get_close_matches(tried.lstrip("-"), by_name) for name in by_name[match]]
    matches = sorted(matches, key=lambda name: not name.startswith("--"))[:3]
    if matches:
        body = Group("Did you mean", "", _suggestion_table([(name, options[name]) for name in matches]))
    else:
        body = f"Run [bold cyan]{escape(command)} --help[/bold cyan] to see its options."
        hint = None
    _print_mistake(title, body, hint)
    ctx.exit(2)


@contextmanager
def _unknown_options_reported():
    try:
        yield
    except Exception as error:
        if type(error).__name__ != "NoSuchOption" or getattr(error, "ctx", None) is None:
            raise
        _report_unknown_option(error.ctx, error.option_name)


class CommandGroup(TyperGroup):
    """Suggests commands from every group, including ones whose names don't look like what people try."""

    def resolve_command(self, ctx, args: list[str]):
        name = args[0] if args else ""
        if name and not name.startswith("-") and self.get_command(ctx, name) is None:
            parents = _command_names(ctx)
            commands = dict(_command_paths(ctx.find_root().command))

            by_name: dict[str, list[str]] = {}
            for path in commands:
                by_name.setdefault(path.split()[-1], []).append(path)
            matches = [path for match in get_close_matches(name, by_name) for path in by_name[match]]
            matches = sorted(matches, key=lambda path: path.split()[:-1] != parents)[:3]
            synonym = COMMAND_SYNONYMS.get(" ".join([*parents, name]))
            if synonym:
                matches = [synonym]

            tried = escape(" ".join(["dev", *parents, name]))
            group_help = escape(" ".join(["dev", *parents, "--help"]))
            scope = f"the {escape(' '.join(parents))} commands" if parents else "all commands"
            if matches:
                rows = [(f"dev {path}", commands[path].get_short_help_str(60)) for path in matches]
                body = Group("Did you mean", "", _suggestion_table(rows))
                hint = f"[dim]{group_help} shows {scope}[/dim]"
            else:
                body = f"Run [bold cyan]{group_help}[/bold cyan] to see {scope}."
                hint = None
            _print_mistake(f"[red]✗ No such command[/red] [bold yellow]{tried}[/bold yellow]", body, hint)
            ctx.exit(2)
        return super().resolve_command(ctx, args)

    def parse_args(self, ctx, args: list[str]):
        with _unknown_options_reported():
            return super().parse_args(ctx, args)

    def invoke(self, ctx):
        with _unknown_options_reported():
            return super().invoke(ctx)


def run_command(
    cmd: list[str],
    cwd: Path | None = None,
    capture: bool = False,
    env: dict | None = None,
    timeout: float | None = None,
) -> subprocess.CompletedProcess | None:
    """Run a command and handle errors.

    Returns None if the command is missing, interrupted, or (when `timeout` is
    set) doesn't finish in time.
    """
    full_env = {**os.environ, **(env or {})}
    try:
        if capture:
            return _record_exit(
                subprocess.run(
                    cmd,
                    cwd=cwd,
                    capture_output=True,
                    text=True,
                    env=full_env,
                    timeout=timeout,
                )
            )
        else:
            return _record_exit(
                subprocess.run(cmd, cwd=cwd, env=full_env, timeout=timeout)
            )
    except FileNotFoundError:
        _record_failed_command(cmd, "not found")
        return None
    except subprocess.TimeoutExpired:
        _record_failed_command(cmd, "timed out")
        return None
    except KeyboardInterrupt:
        global last_command_interrupted
        last_command_interrupted = True
        console.print("\n[yellow]Interrupted[/yellow]")
        return None


def link_polar_self(keep_valid: bool = False) -> bool:
    """Point the API's own Polar integration at the seeded Polar organization.

    Returns whether new values reached the env files. With `keep_valid`, a token the database
    still accepts is left alone, since a new one breaks a running API until it restarts.
    """
    command = ["uv", "run", "python", "-m", "scripts.seeds_load", "polar-self-env"]
    if keep_valid:
        command.append("--keep-valid")
    result = run_command(command, cwd=SERVER_DIR, capture=True)
    if not result or result.returncode != 0:
        return False

    values = dict(
        line.strip().split("=", 1)
        for line in result.stdout.splitlines()
        if line.startswith("POLAR_") and "=" in line
    )
    if not values:
        return False
    update_secrets(values)
    rebuilt = run_command([str(ROOT_DIR / "dev" / "setup-environment")], capture=True)
    if not rebuilt or rebuilt.returncode != 0:
        console.print(
            "  [yellow]Saved a new Polar self-integration token, but the env files could not be rebuilt.[/yellow]"
        )
        console.print("  [yellow]Run dev/setup-environment by hand to see why.[/yellow]")
        return False
    return True


def check_command_exists(cmd: str) -> bool:
    """Check if a command exists in PATH."""
    return shutil.which(cmd) is not None


def is_docker_running() -> bool:
    """Check if the Docker daemon is reachable.

    Uses a timeout so a wedged daemon (socket present but unresponsive) fails
    fast instead of hanging the CLI.
    """
    result = run_command(["docker", "info"], capture=True, timeout=10)
    return result is not None and result.returncode == 0


def get_command_version(cmd: str, version_flag: str = "--version") -> str | None:
    """Get the version of a command."""
    result = run_command([cmd, version_flag], capture=True)
    if result and result.returncode == 0:
        return result.stdout.strip().split("\n")[0]
    return None


def is_port_in_use(port: int) -> bool:
    """Check if a port is in use."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(("127.0.0.1", port)) == 0


def find_available_port(start_port: int, max_attempts: int = 100) -> int:
    """Find an available port starting from start_port."""
    for offset in range(max_attempts):
        port = start_port + offset
        if not is_port_in_use(port):
            return port
    raise RuntimeError(f"Could not find available port starting from {start_port}")


def step_spinner(message: str):
    """Return a Rich Live spinner with consistent indentation matching step_status."""
    spinner = Spinner("dots", text=Text(f" {message}", style="bold"))
    return Live(
        Padding(spinner, (0, 0, 0, 2)),
        console=console,
        refresh_per_second=12,
        transient=True,
    )


def run_with_live_status(cmd: list[str], message: str) -> subprocess.CompletedProcess | None:
    """Run a long, quiet command behind a spinner showing its latest output and elapsed time.

    The command writes to a pseudo-terminal, so tools that only report progress
    to a terminal, like softwareupdate's download, still do.
    """
    master, slave = pty.openpty()
    try:
        process = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=slave, stderr=slave)
    except FileNotFoundError:
        os.close(master)
        os.close(slave)
        _record_failed_command(cmd, "not found")
        return None
    os.close(slave)
    chunks: list[str] = []

    def read_output() -> None:
        while True:
            try:
                chunk = os.read(master, 1024)
            except OSError:
                return
            if not chunk:
                return
            chunks.append(chunk.decode(errors="replace"))

    reader = threading.Thread(target=read_output, daemon=True)
    reader.start()
    started = time.monotonic()
    spinner = Spinner("dots", text=Text(f" {message}", style="bold"))
    with Live(Padding(spinner, (0, 0, 0, 2)), console=console, refresh_per_second=8, transient=True):
        while process.poll() is None:
            lines = [line.strip() for line in re.split(r"[\r\n]", "".join(chunks)) if line.strip()]
            minutes, seconds = divmod(int(time.monotonic() - started), 60)
            spinner.update(text=Text(f" {lines[-1] if lines else message}  {minutes}m {seconds:02d}s", style="bold"))
            time.sleep(0.25)
    reader.join(timeout=2)
    os.close(master)
    return _record_exit(
        subprocess.CompletedProcess(cmd, process.returncode, stdout="".join(chunks), stderr="")
    )


def step_status(success: bool, message: str, detail: str = "") -> None:
    """Print a step status line."""
    icon = "[green]✓[/green]" if success else "[red]✗[/red]"
    if detail:
        console.print(f"  {icon} {message}  [dim]{detail}[/dim]")
    else:
        console.print(f"  {icon} {message}")


def step_failed(
    message: str,
    detail: str,
    result: subprocess.CompletedProcess | None = None,
    hints: tuple[str, ...] = (),
    lines: int = 30,
) -> None:
    """Report a failed step: status line, the command's output tail, then how to fix it."""
    step_status(False, message, detail)
    print_output_tail(result, lines)
    if hints:
        console.print("  [bold]To fix:[/bold]")
        for hint in hints:
            console.print(f"    • {hint}")


def print_output_tail(
    result: subprocess.CompletedProcess | None, lines: int = 30, max_line_length: int = 200
) -> None:
    """Print the last lines of a failed command's output, stdout and stderr combined."""
    if result is None:
        return
    output = "\n".join(part.strip() for part in (result.stdout, result.stderr) if part and part.strip())
    if not output:
        return
    tail = [
        line if len(line) <= max_line_length else line[: max_line_length - 1] + "…"
        for line in output.splitlines()[-lines:]
    ]
    console.print(Padding(Text("\n".join(tail), style="dim"), (0, 0, 0, 4)))


_BROKEN_CLT_MARKERS = (
    "tapi error",
    "unknown architecture",
    "linker command failed",
    "xcrun: error",
    "invalid active developer path",
    "does not contain",
)


def looks_like_broken_clt(output: str) -> bool:
    """Whether build output points at outdated or broken macOS Command Line Tools."""
    lowered = output.lower()
    return any(marker in lowered for marker in _BROKEN_CLT_MARKERS)


CLT_DEVELOPER_DIR = "/Library/Developer/CommandLineTools"


def check_clt_can_link(env: dict | None = None) -> bool:
    """Compile and link a trivial program against a system framework.

    An outdated or half-updated Command Line Tools install passes `xcode-select -p`
    but fails here, the same way native Python extensions fail later in `uv sync`.
    """
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "clt_check.c"
        source.write_text("int main(void) { return 0; }\n")
        result = run_command(
            ["cc", "-framework", "CoreFoundation", "-o", str(Path(tmp) / "clt_check"), str(source)],
            capture=True,
            env=env,
            timeout=60,
        )
    return result is not None and result.returncode == 0


def use_native_toolchain() -> str | None:
    """Make native builds work for this run, or None when no toolchain can link.

    An Xcode older than macOS (Xcode 26 on macOS 27) has no SDK for it, so xcrun
    pairs Xcode's old linker with the Command Line Tools' newer SDK, which that
    linker can't read. The Command Line Tools' own compiler can, so every command
    dev runs afterwards uses it instead.
    """
    if check_clt_can_link():
        return "installed"
    clt_env = {"DEVELOPER_DIR": CLT_DEVELOPER_DIR}
    if check_clt_can_link(clt_env):
        os.environ.update(clt_env)
        return "using the Command Line Tools, your Xcode is older than this macOS"
    return None


def print_clt_repair_hint() -> None:
    """Explain how to fix Command Line Tools that can't build native code."""
    console.print(
        "  [yellow]The macOS Command Line Tools can't build native code."
        " This happens when they are outdated or only partially updated.[/yellow]"
    )
    console.print("  Fix them, then run [bold]dev up[/bold] again:")
    console.print(
        "    1. System Settings → General → Software Update:"
        " install the [bold]Command Line Tools for Xcode[/bold] update if one is offered"
    )
    console.print(
        '       (or: [bold]softwareupdate --list[/bold], then [bold]softwareupdate --install "<label>"[/bold])'
    )
    console.print(
        "    2. If no update is offered, reinstall them:"
        " [bold]sudo rm -rf /Library/Developer/CommandLineTools && xcode-select --install[/bold]"
    )


def required_pnpm_version() -> str | None:
    """The pnpm version pinned in clients/package.json, if any."""
    try:
        manager = json.loads((CLIENTS_DIR / "package.json").read_text()).get("packageManager", "")
    except (OSError, ValueError):
        return None
    return manager.removeprefix("pnpm@") if manager.startswith("pnpm@") else None


def install_pnpm() -> subprocess.CompletedProcess | None:
    """Install the pinned pnpm via corepack, falling back to npm."""
    spec = f"pnpm@{required_pnpm_version() or 'latest'}"
    result = run_command(["corepack", "enable"], capture=True)
    if result and result.returncode == 0:
        result = run_command(["corepack", "prepare", spec, "--activate"], capture=True)
        if result and result.returncode == 0:
            return result
    return run_command(["npm", "install", "-g", spec], capture=True)


def working_pnpm_version() -> str | None:
    """The version pnpm reports inside clients/, or None when it isn't the pinned one.

    A current pnpm switches itself to the pinned `packageManager` version on every
    call. One too old to bootstrap that version fails here, and one that doesn't
    switch at all reports its own version instead.
    """
    result = run_command(["pnpm", "--version"], cwd=CLIENTS_DIR, capture=True)
    if result is None or result.returncode != 0:
        return None
    version = result.stdout.strip()
    pinned = required_pnpm_version()
    if not version or (pinned and version != pinned):
        return None
    return version


def ensure_pnpm() -> bool:
    """Make sure pnpm can run the pinned version, installing it when it can't."""
    version = working_pnpm_version()
    if version:
        step_status(True, "pnpm", version)
        return True

    pinned = required_pnpm_version() or "latest"
    stale = shutil.which("pnpm")
    if stale:
        console.print(f"  [yellow]pnpm at {stale} can't run the pinned {pinned}, installing it...[/yellow]")
    else:
        console.print("  [yellow]pnpm not found, installing...[/yellow]")

    result = install_pnpm()
    version = working_pnpm_version()
    if version:
        step_status(True, "pnpm", f"installed ({version})")
        return True

    resolved = shutil.which("pnpm")
    hints = [f"Install it manually: [bold]npm install -g pnpm@{pinned}[/bold], then run dev up again"]
    if resolved and "homebrew" in resolved.lower():
        hints.insert(0, f"Your shell picks the Homebrew pnpm at {resolved} first: [bold]brew upgrade pnpm[/bold]")
    elif resolved:
        hints.insert(0, f"Your shell picks {resolved} first: upgrade or remove that install")
    step_failed("pnpm", f"can't run the pinned {pinned}", result, tuple(hints))
    return False


def check_env_file_exists(path: Path) -> bool:
    """Check if an environment file exists."""
    return path.exists()


def check_venv_exists() -> bool:
    """Check if Python virtual environment exists."""
    return (SERVER_DIR / ".venv").exists()


def check_node_modules_exists() -> bool:
    """Check if node_modules exists."""
    return (CLIENTS_DIR / "node_modules").exists()


def check_email_binary_exists() -> bool:
    """Check if email binary exists."""
    return (SERVER_DIR / "emails" / "node_modules").exists()
