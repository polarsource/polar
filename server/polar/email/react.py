import re
from typing import TYPE_CHECKING

import anyio
import anyio.abc

from polar.config import settings

if TYPE_CHECKING:
    from .schemas import Email


def _transform_avatar_urls_for_email(props_json: str) -> str:
    """Transform logo.dev avatar URLs to use monogram fallback instead of 404."""
    return re.sub(
        r'(https://img\.logo\.dev/[^"]*?)fallback=404',
        r"\1fallback=monogram",
        props_json,
    )


async def render_from_json(template: str, props_json: str) -> str:
    async with await anyio.open_process(
        [settings.EMAIL_RENDERER_BINARY_PATH, template]
    ) as process:
        assert process.stdin is not None
        assert process.stdout is not None
        assert process.stderr is not None
        stdin = process.stdin
        stdout = bytearray()
        stderr = bytearray()

        async def _feed() -> None:
            try:
                await stdin.send(props_json.encode("utf-8"))
            except anyio.BrokenResourceError, BrokenPipeError, ConnectionResetError:
                pass
            finally:
                await stdin.aclose()

        async def _drain(
            stream: anyio.abc.ByteReceiveStream, buffer: bytearray
        ) -> None:
            async for chunk in stream:
                buffer.extend(chunk)

        async with anyio.create_task_group() as tg:
            tg.start_soon(_feed)
            tg.start_soon(_drain, process.stdout, stdout)
            tg.start_soon(_drain, process.stderr, stderr)
        returncode = await process.wait()

    if returncode != 0:
        raise Exception(f"Error in react-email process: {stderr.decode('utf-8')}")
    return stdout.decode("utf-8")


def serialize_email_props(email: "Email") -> str:
    props_json = email.props.model_dump_json()
    return _transform_avatar_urls_for_email(props_json)


async def render_email_template(email: "Email") -> str:
    return await render_from_json(email.template, serialize_email_props(email))


__all__ = ["render_email_template", "render_from_json", "serialize_email_props"]
