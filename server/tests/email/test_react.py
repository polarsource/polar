import stat
from pathlib import Path

import pytest
from pytest_mock import MockerFixture

from polar.config import settings
from polar.email.react import render_from_json


@pytest.fixture
def fake_renderer(tmp_path: Path, mocker: MockerFixture) -> Path:
    """A stand-in renderer that echoes template and the props it got on stdin."""
    binary = tmp_path / "react-email-pkg"
    binary.write_text(
        '#!/bin/sh\nprintf "%s:" "$1"\ncat\n',
    )
    binary.chmod(binary.stat().st_mode | stat.S_IEXEC)
    mocker.patch.object(settings, "EMAIL_RENDERER_BINARY_PATH", binary)
    return binary


class TestRenderFromJson:
    async def test_passes_props_over_stdin(self, fake_renderer: Path) -> None:
        html = await render_from_json("order_confirmation", '{"email": "a@b.c"}')

        assert html == 'order_confirmation:{"email": "a@b.c"}'

    async def test_props_larger_than_argv_limit(self, fake_renderer: Path) -> None:
        # Larger than Linux's per-argument limit (MAX_ARG_STRLEN, 128 KiB)
        props_json = '{"benefits": "' + "x" * (1024 * 1024) + '"}'

        html = await render_from_json("order_confirmation", props_json)

        assert html == f"order_confirmation:{props_json}"

    async def test_renderer_failure_raises(
        self, tmp_path: Path, mocker: MockerFixture
    ) -> None:
        binary = tmp_path / "react-email-pkg"
        binary.write_text('#!/bin/sh\necho "boom" >&2\nexit 1\n')
        binary.chmod(binary.stat().st_mode | stat.S_IEXEC)
        mocker.patch.object(settings, "EMAIL_RENDERER_BINARY_PATH", binary)

        with pytest.raises(Exception, match="boom"):
            await render_from_json("order_confirmation", "{}")
