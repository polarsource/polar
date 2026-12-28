import math
from typing import overload
from urllib.parse import urlencode

from fastapi import FastAPI, Request, WebSocket
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.requests import HTTPConnection
from fastapi.responses import JSONResponse, RedirectResponse

from polar.config import settings
from polar.exceptions import (
    PolarError,
    PolarRedirectionError,
    PolarRequestValidationError,
)


@overload
async def polar_exception_handler(
    connection: Request, exc: Exception
) -> JSONResponse: ...


@overload
async def polar_exception_handler(connection: WebSocket, exc: Exception) -> None: ...


@overload
async def polar_exception_handler(
    connection: HTTPConnection, exc: Exception
) -> JSONResponse | None: ...


async def polar_exception_handler(
    connection: HTTPConnection, exc: Exception
) -> JSONResponse | None:
    assert isinstance(exc, PolarError)
    response = JSONResponse(
        status_code=exc.status_code,
        content={"error": type(exc).__name__, "detail": jsonable_encoder(exc.detail)},
        headers=exc.headers,
    )
    if isinstance(connection, WebSocket):
        await connection.send_denial_response(response)
        return None
    return response


async def request_validation_exception_handler(
    request: Request, exc: Exception
) -> JSONResponse:
    assert isinstance(exc, (RequestValidationError, PolarRequestValidationError))
    return JSONResponse(
        status_code=422,
        content={
            "error": type(exc).__name__,
            "detail": jsonable_encoder(
                exc.errors(),
                custom_encoder={
                    bytes: _encode_bytes_safely,
                    float: _encode_float_safely,
                    str: _encode_str_safely,
                },
            ),
        },
    )


def _encode_bytes_safely(value: bytes) -> str:
    return value.decode("utf-8", errors="replace")


def _encode_float_safely(value: float) -> float | str:
    return value if math.isfinite(value) else str(value)


def _encode_str_safely(value: str) -> str:
    return value.encode("utf-8", errors="replace").decode("utf-8")


async def polar_redirection_exception_handler(
    request: Request, exc: Exception
) -> RedirectResponse:
    assert isinstance(exc, PolarRedirectionError)
    error_url_params = urlencode(
        {
            "message": exc.message,
            "return_to": exc.return_to or settings.FRONTEND_DEFAULT_RETURN_PATH,
        }
    )
    error_url = f"{settings.generate_frontend_url('/error')}?{error_url_params}"
    return RedirectResponse(error_url, exc.status_code)


def add_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(
        PolarRedirectionError, polar_redirection_exception_handler
    )

    app.add_exception_handler(
        RequestValidationError, request_validation_exception_handler
    )
    app.add_exception_handler(
        PolarRequestValidationError, request_validation_exception_handler
    )
    app.add_exception_handler(PolarError, polar_exception_handler)
