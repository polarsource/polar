"""Generate environment files."""

from shared import (
    CLIENTS_DIR,
    ROOT_DIR,
    SERVER_DIR,
    Context,
    check_env_file_exists,
    run_command,
    step_failed,
    step_status,
)

NAME = "Setting up environment files"


def run(ctx: Context) -> bool:
    """Generate .env files using setup-environment script."""
    env_files = (
        ROOT_DIR / ".env",
        SERVER_DIR / ".env",
        CLIENTS_DIR / "apps" / "web" / ".env.local",
    )
    if all(map(check_env_file_exists, env_files)) and not (ctx.clean or ctx.database_name):
        step_status(True, "Environment files", "exist")
        return True

    setup_script = ROOT_DIR / "dev" / "setup-environment"
    command: list[str] = [str(setup_script)]
    if ctx.database_name:
        command.extend(["--database-name", ctx.database_name])
    result = run_command(command, capture=False)

    if result and result.returncode == 0:
        step_status(True, "Environment files", "generated")
        return True
    else:
        step_failed(
            "Environment files",
            "generation failed",
            hints=(
                "The error above comes from dev/setup-environment; run [bold]./dev/setup-environment[/bold] directly to retry",
                "Docker Compose needs the workspace .env before starting the containers",
            ),
        )
        return False
