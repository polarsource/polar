import gc
import os
from pathlib import Path

os.environ["POLAR_ENV"] = "testing"

# Avoid re-scanning long-lived import/fixture objects on every GC pass; speeds up tests.
gc.disable()

import pytest

_ci_collection_paths: set[Path] | None = None
if test_files_path := os.environ.get("POLAR_TEST_FILES"):
    test_files = {
        Path(__file__).parents[1] / file
        for file in Path(test_files_path).read_text().splitlines()
    }
    _ci_collection_paths = test_files | {
        parent for file in test_files for parent in file.parents
    }


def pytest_ignore_collect(collection_path: Path) -> bool | None:
    if _ci_collection_paths is not None:
        return collection_path not in _ci_collection_paths
    return None


def pytest_collection_finish(session: pytest.Session) -> None:
    gc.enable()
    gc.collect()
    gc.freeze()
    gc.set_threshold(100_000, 50, 100)


def pytest_configure(config: pytest.Config) -> None:
    is_controller = (
        config.getoption("dist", "no") != "no"
        and bool(config.getoption("tx", []))
        and not hasattr(config, "workerinput")
        and not config.option.collectonly
    )
    if is_controller:
        gc.enable()
    else:
        from tests import fixtures

        globals().update(
            {
                name: value
                for name, value in vars(fixtures).items()
                if not name.startswith("_") and not name.startswith("pytest_")
            }
        )
    config.addinivalue_line(
        "markers",
        "keep_session_state: Disable automatic session clearing before HTTP requests (for old tests only)",
    )


def pytest_generate_tests(metafunc: pytest.Metafunc) -> None:
    from tests.fixtures.auth import pytest_generate_tests as generate_auth
    from tests.fixtures.base import pytest_generate_tests_api_version

    pytest_generate_tests_api_version(metafunc)
    generate_auth(metafunc)


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    tinybird_files = set(
        (Path(__file__).parent / "tinybird-files.txt").read_text().splitlines()
    )
    shared_tinybird_workspace = bool(
        os.environ.get("POLAR_TEST_TINYBIRD_TOKEN")
        or os.environ.get("POLAR_TEST_TINYBIRD_TOKEN_FILE")
    )
    for item in items:
        if "tinybird_workspace" in getattr(item, "fixturenames", ()):
            item.add_marker(pytest.mark.tinybird)
            group_name = (
                f"tinybird:{item.nodeid.split('::', 1)[0]}"
                if shared_tinybird_workspace
                else "tinybird"
            )
            item.add_marker(pytest.mark.xdist_group(name=group_name))
        if (
            os.environ.get("POLAR_TEST_XDIST") == "true"
            and item.get_closest_marker("tinybird")
            and item.nodeid.split("::", 1)[0] not in tinybird_files
        ):
            raise pytest.UsageError(
                f"Add {item.nodeid.split('::', 1)[0]} to tests/tinybird-files.txt "
                "so the Tinybird CI job runs it."
            )
