import typing
from collections import defaultdict
from dataclasses import dataclass
from uuid import UUID

from authlib.oauth2.rfc6749 import (
    JsonPayload,
    JsonRequest,
    OAuth2Payload,
    OAuth2Request,
)
from starlette.datastructures import URL, ImmutableMultiDict, UploadFile
from starlette.requests import Request

from polar.auth.models import AuthSubject
from polar.models import OAuth2Client, User

from .sub_type import SubTypeValue


@dataclass
class ClientConfigurationCredential:
    value: str

    def check_client(self, client: OAuth2Client) -> bool:
        return client.check_registration_access_token(self.value)


class RequestPathParamsMixin:
    _request: Request

    @property
    def path_params(self) -> dict[str, typing.Any]:
        return self._request.path_params


class StarletteOAuth2Payload(OAuth2Payload):
    def __init__(self, request: Request) -> None:
        # Merge query parameters and form data into a single dictionary
        self._form_datalist = self._to_datalist(request._form)
        datalist = self._to_datalist(request.query_params)
        for key, values in self._form_datalist.items():
            datalist.setdefault(key, []).extend(values)
        self._datalist: dict[str, list[str]] = datalist
        self._data = {k: v[0] for k, v in self._datalist.items()}

    @property
    def data(self) -> dict[str, str]:
        return self._data

    @property
    def datalist(self) -> dict[str, list[str]]:
        return self._datalist

    @property
    def form_datalist(self) -> dict[str, list[str]]:
        return self._form_datalist

    @staticmethod
    def _to_datalist(
        source: ImmutableMultiDict[str, str | UploadFile] | None,
    ) -> dict[str, list[str]]:
        datalist: dict[str, list[str]] = defaultdict(list)
        if source is not None:
            for key, value in source.multi_items():
                if not isinstance(value, UploadFile):
                    datalist[key].append(value)
        return dict(datalist)


class StarletteOAuth2Request(OAuth2Request[OAuth2Client, SubTypeValue]):
    payload: StarletteOAuth2Payload
    organization_ids: list[UUID] | None = None
    requires_single_organization = False
    auth_time: int | None
    amr: list[str] | None
    acr: str | None

    def __init__(self, request: Request):
        super().__init__(request.method, str(request.url), headers=request.headers)
        self.user = getattr(request.state, "user", None)
        self.auth_subject: AuthSubject[User] | None = getattr(
            request.state, "auth_subject", None
        )
        self.payload = StarletteOAuth2Payload(request)
        self._args = dict(request.query_params)

    @property
    def args(self) -> dict[str, str]:
        return self._args

    @property
    def form(self) -> dict[str, str]:
        return {k: values[-1] for k, values in self.payload.form_datalist.items()}


class StarletteJsonPayload(JsonPayload):
    def __init__(self, request: Request) -> None:
        self._data = getattr(request.state, "parsed_data", None)

    @property
    def data(self) -> dict[str, str]:
        return self._data or {}


class StarletteJsonRequest(RequestPathParamsMixin, JsonRequest):
    user: User | None

    def __init__(self, request: Request):
        super().__init__(request.method, str(request.url), request.headers)
        self.user = getattr(request.state, "user", None)
        self.payload = StarletteJsonPayload(request)
        self._request = request

    def url_for(self, name: str, /, **path_params: typing.Any) -> URL:
        return self._request.url_for(name, **path_params)
