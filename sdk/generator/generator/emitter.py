import abc
import dataclasses
import pathlib
import re
import subprocess
import tomllib
import typing
from typing import Literal

from jinja2 import Environment, FileSystemLoader, Template

from generator.ir import APIIR, APIVersion, LiteralType

_LOOP_DIRECTORY_PATTERN = re.compile(r"^\[\[([\w\.]+)\]\]$")
REDIS_DIRECTORY = pathlib.Path(__file__).parent.parent / "redis"
_LITERAL_BREAKERS = ("`", "${", '"""', "\\")


def _load_redis_scripts(directory: pathlib.Path) -> dict[str, str]:
    scripts = {}
    for path in sorted(directory.glob("*.lua")):
        script = path.read_text()
        if breaker := next((b for b in _LITERAL_BREAKERS if b in script), None):
            raise ValueError(
                f"{path.name} contains {breaker!r}, which breaks its literal"
            )
        scripts[path.stem] = script
    return scripts


def load_redis_scripts() -> dict[str, dict[str, str]]:
    return {
        "common": _load_redis_scripts(REDIS_DIRECTORY),
        "outpost": _load_redis_scripts(REDIS_DIRECTORY / "outpost"),
        "queue": _load_redis_scripts(REDIS_DIRECTORY / "queue"),
    }


def load_redis_constants() -> dict[str, typing.Any]:
    return tomllib.loads((REDIS_DIRECTORY / "constants.toml").read_text())


PrereleaseLabel = Literal["alpha", "beta", "rc"]
_PRERELEASE_PATTERN = re.compile(r"^(alpha|beta|rc)\.(\d+)$")


@dataclasses.dataclass(frozen=True)
class Prerelease:
    label: PrereleaseLabel
    number: int

    @classmethod
    def parse(cls, value: str) -> Prerelease:
        match = _PRERELEASE_PATTERN.match(value)
        if not match:
            raise ValueError(
                f"Invalid prerelease '{value}'. "
                "Expected <label>.<number> where label is one of: alpha, beta, rc."
            )
        label = typing.cast(PrereleaseLabel, match.group(1))
        return cls(label=label, number=int(match.group(2)))

    def __str__(self) -> str:
        return f"{self.label}.{self.number}"


class EmitterBase(abc.ABC):
    def __init__(
        self,
        ir: APIIR,
        version: str,
        templates_dir: pathlib.Path | str,
        *,
        prerelease: Prerelease | None = None,
    ):
        self.ir = ir
        self.version = version
        self.prerelease = prerelease
        self.templates_dir = pathlib.Path(templates_dir)
        self.env = Environment(
            loader=FileSystemLoader(self.templates_dir),
            trim_blocks=True,
            lstrip_blocks=True,
        )
        self.setup_environment()

    @abc.abstractmethod
    def emit(self, root_directory: pathlib.Path | str) -> None: ...

    @abc.abstractmethod
    def get_version_string(self, api: APIVersion) -> str: ...

    @abc.abstractmethod
    def format_version(self) -> str:
        """Return the full SDK version string formatted for the target language."""

    def setup_environment(self) -> None:
        """Setup the Jinja2 environment with default context and filters.

        Override this method in subclasses to add custom filters, globals, or extensions.
        """

    def run_post_actions(self, root_directory: pathlib.Path | str) -> None:
        """Run any post-processing actions after emitting files.

        Override this method in subclasses to perform actions like formatting or linting.
        """

    def get_context(self) -> dict[str, typing.Any]:
        """Get the context dictionary for template rendering.

        Override this method in subclasses to add custom context variables.
        """
        return {
            "ir": self.ir,
            "version": self.format_version(),
            "redis_scripts": load_redis_scripts(),
            "redis_constants": load_redis_constants(),
        }

    def get_version_context(self, api: APIVersion) -> dict[str, typing.Any]:
        """Get the context dictionary for template rendering for a specific API version.

        Override this method in subclasses to add custom context variables for a specific version.
        """
        return {
            "ir": self.ir,
            "api": api,
            "customer_selectors": api.query_selectors(
                "customer_meters:list", ("customer_id", "external_customer_id")
            ),
            "meter_selectors": api.query_selectors(
                "customer_meters:list", ("meter_id", "external_meter_id")
            ),
            # The fallback without Outpost filters grants by benefit ID or external ID.
            "benefit_checks": len(
                api.query_selectors(
                    "benefit-grants:list", ("benefit_id", "external_benefit_id")
                )
            )
            == 2,
            # Outpost applies a customer's state webhook once it carries its version.
            "state_webhooks": any(
                model.name == "WebhookCustomerStateChangedPayload"
                and any(field.name == "state_version" for field in model.fields)
                for model in api.webhooks
            ),
            "version": self.get_version_string(api),
            "webhook_event_types": self._get_webhook_event_types(api),
        }

    def copy_file(
        self, source: pathlib.Path | str, destination: pathlib.Path | str
    ) -> None:
        """Copy a file from source to destination."""
        source_path = pathlib.Path(source)
        destination_path = pathlib.Path(destination)
        self.ensure_directory(destination_path.parent)
        destination_path.write_bytes(source_path.read_bytes())

    def render_file(
        self,
        source: pathlib.Path | str,
        destination: pathlib.Path | str,
        context: dict[str, typing.Any],
    ) -> None:
        """Render a single template file with the context."""
        template = self.env.get_template(str(source))
        content = template.render(**context)
        self._write_file(destination, content)

    def ensure_directory(self, path: pathlib.Path | str) -> pathlib.Path:
        """Create directory and all parent directories if they don't exist."""
        path = pathlib.Path(path)
        path.mkdir(parents=True, exist_ok=True)
        return path

    def run_command(self, command: str, cwd: pathlib.Path | str | None = None) -> None:
        """Run a shell command in the specified working directory."""
        cwd_path = pathlib.Path(cwd) if cwd else None
        subprocess.run(command, shell=True, check=True, cwd=cwd_path)

    def _write_file(
        self, path: pathlib.Path | str, content: str, *, overwrite: bool = True
    ) -> pathlib.Path:
        """Write content to a file, creating parent directories as needed."""
        path = pathlib.Path(path)
        self.ensure_directory(path.parent)
        if not overwrite and path.exists():
            return path
        path.write_text(content, encoding="utf-8")
        return path

    def _load_template(self, template_name: str) -> Template:
        """Load a Jinja2 template from the templates directory."""
        return self.env.get_template(template_name)

    def _render_template(
        self,
        template: Template | str,
        **context,
    ) -> str:
        """Render a Jinja2 template with the given context."""
        if isinstance(template, str):
            template = self._load_template(template)
        return template.render(**context)

    def _get_webhook_event_types(self, api: APIVersion) -> list[str]:
        event_types: set[str] = set()
        for model in api.webhooks:
            for field in model.fields:
                if (
                    field.name == "type"
                    and isinstance(field.type, LiteralType)
                    and isinstance(field.type.value, str)
                ):
                    event_types.add(field.type.value)
        return sorted(event_types)
