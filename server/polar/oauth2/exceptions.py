from typing import ClassVar, Literal

from authlib.oauth2.rfc6750 import InvalidTokenError as _InvalidTokenError
from pydantic import BaseModel, Field, create_model

from polar.config import settings
from polar.exceptions import get_resource_metadata_attribute


class _BearerTokenError(_InvalidTokenError):
    """
    A bearer token error, returned as `{"error": ..., "error_description": ...}`
    with a `WWW-Authenticate` header (RFC 6750).
    """

    _schema: ClassVar[type[BaseModel] | None] = None

    @classmethod
    def schema(cls) -> type[BaseModel]:
        if (schema := cls.__dict__.get("_schema")) is not None:
            return schema
        error_literal = Literal[cls.error]  # type: ignore
        cls._schema = create_model(
            cls.__name__,
            error=(error_literal, Field(examples=[cls.error])),
            error_description=(str, ...),
        )
        return cls._schema


class InvalidTokenError(_BearerTokenError):
    def __init__(
        self,
        description: str | None = None,
        extra_attributes: dict[str, str] | None = None,
    ) -> None:
        super().__init__(
            description,
            realm=settings.WWW_AUTHENTICATE_REALM,
            extra_attributes={
                **get_resource_metadata_attribute(),
                **(extra_attributes or {}),
            },
        )


class InsufficientScopeError(_BearerTokenError):
    """The request requires higher privileges than provided by the
    access token. The resource server SHOULD respond with the HTTP
    403 (Forbidden) status code and MAY include the "scope"
    attribute with the scope necessary to access the protected
    resource.

    https://tools.ietf.org/html/rfc6750#section-3.1

    We don't use the one provided by Authlib because it doesn't have
    the logic to handle the headers attribute, contrary to `InvalidTokenError` 🤷‍♂️
    """

    error = "insufficient_scope"
    description = (
        "The request requires higher privileges than provided by the access token."
    )
    status_code = 403

    def __init__(self, required_scopes: set[str]) -> None:
        scopes = sorted(required_scopes)
        super().__init__(
            f"{self.description} Any of these scopes grants access: {', '.join(scopes)}.",
            realm=settings.WWW_AUTHENTICATE_REALM,
            extra_attributes={"scope": " ".join(scopes)},
        )


__all__ = ["InsufficientScopeError", "InvalidTokenError"]
