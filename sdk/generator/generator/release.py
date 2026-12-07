import concurrent.futures
import re
import subprocess
import sys

import keepachangelog

from generator.docs_openapi import generate_docs_openapi
from generator.emitter import Prerelease
from generator.openapi import GENERATOR_DIR, ROOT, generate_openapi

TARGETS = {
    "python": "sdk/python",
    "typescript": "sdk/typescript",
    "python-internal": "server/packages/sdk",
}
GENERATED_PATHS = ["docs/openapi", *TARGETS.values(), "server/uv.lock"]
OPENAPI_DIRECTORY = GENERATOR_DIR / "openapi"
CHANGELOG_PATH = ROOT / "sdk" / "CHANGELOG.md"


def validate_version(version: str) -> bool:
    pattern = r"^\d+\.\d+\.\d+$"
    return bool(re.match(pattern, version))


def regenerate_openapi() -> None:
    generate_openapi(OPENAPI_DIRECTORY)


def generate_sdk(
    language: str, version: str, prerelease: Prerelease | None = None
) -> None:
    openapi_files = list((GENERATOR_DIR / "openapi").glob("*.json"))
    cmd = [
        sys.executable,
        "-m",
        "cli",
        "generate",
        *openapi_files,
        str(ROOT / TARGETS[language]),
        "--language",
        language,
        "--version",
        version,
        "--clear",
    ]
    if prerelease is not None:
        cmd += ["--prerelease", str(prerelease)]
    subprocess.run(cmd, cwd=GENERATOR_DIR, check=True)


def generate_all_sdks(version: str, prerelease: Prerelease | None = None) -> None:
    with concurrent.futures.ThreadPoolExecutor() as executor:
        futures = {
            executor.submit(generate_sdk, language, version, prerelease): language
            for language in TARGETS
        }
        for future in concurrent.futures.as_completed(futures):
            language = futures[future]
            try:
                future.result()
                print(f"Generated {language} SDK")
            except Exception as e:
                print(f"Error generating {language} SDK: {e}", file=sys.stderr)
                raise


def create_git_commit(version: str, prerelease: Prerelease | None = None) -> None:
    release_label = f"{version}-{prerelease}" if prerelease else version
    paths = GENERATED_PATHS if prerelease else [*GENERATED_PATHS, "sdk/CHANGELOG.md"]
    for path in paths:
        subprocess.run(["git", "add", path], cwd=ROOT, check=True)
    subprocess.run(
        ["git", "commit", "-m", f"sdk[release]: {release_label}"],
        cwd=ROOT,
        check=True,
    )


def validate_changelog(version: str) -> None:
    changelog = keepachangelog.to_dict(str(CHANGELOG_PATH), show_unreleased=True)
    if version in changelog:
        raise ValueError(f"Changelog already contains version {version}")
    if not any(
        entries
        for category, entries in changelog.get("unreleased", {}).items()
        if category != "metadata"
    ):
        raise ValueError("Add release notes to sdk/CHANGELOG.md under [Unreleased]")


def release_sdk(
    version: str,
    prerelease: Prerelease | None = None,
    skip_openapi: bool = False,
    skip_commit: bool = False,
    dry_run: bool = False,
) -> None:
    if not validate_version(version):
        print(f"Error: Invalid version format: {version}", file=sys.stderr)
        print("Expected format: X.Y.Z", file=sys.stderr)
        sys.exit(1)

    release_label = f"{version}-{prerelease}" if prerelease else version
    print(f"Releasing SDK version: {release_label}")

    if dry_run:
        print("[DRY RUN] Would perform:")
        if not skip_openapi:
            print("  - Regenerate OpenAPI specs")
        print("  - Regenerate public and internal Python SDKs")
        print("  - Regenerate TypeScript SDK")
        print("  - Regenerate docs OpenAPI schema with SDK code samples")
        if prerelease is None:
            print("  - Release [Unreleased] changelog entries")
        if not skip_commit:
            print("  - Create git commit")
        return

    try:
        if prerelease is None:
            validate_changelog(version)

        if not skip_openapi:
            print("Regenerating OpenAPI spec...")
            regenerate_openapi()

        generate_all_sdks(version, prerelease)
        generate_docs_openapi(
            list(OPENAPI_DIRECTORY.glob("*.json")),
            sdk_version=release_label,
        )
        if prerelease is None:
            keepachangelog.release(str(CHANGELOG_PATH), version)

        if not skip_commit:
            print("Creating git commit...")
            create_git_commit(version, prerelease)

        print(f"\nSuccessfully prepared SDK v{release_label} for release")

    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        raise SystemExit(1) from e
