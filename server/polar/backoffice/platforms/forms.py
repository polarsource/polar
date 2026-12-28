import contextlib
from collections.abc import Generator
from typing import Annotated, Any

from pydantic import Field, StringConstraints
from pydantic_core import ErrorDetails
from tagflow import tag, text

from polar.auth.scope import PLATFORM_WORKLOAD_SCOPES
from polar.backoffice import forms
from polar.backoffice.components import button
from polar.config import settings
from polar.federation_policy.schemas import (
    Claim,
    Issuer,
    PlatformFederationPolicyCreate,
    PlatformScopes,
)


class CreatePlatformForm(forms.BaseForm):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)] = (
        Field(title="Name")
    )


def render_policy_presets() -> None:
    cli_environment = "sandbox" if settings.is_sandbox() else "production"
    presets = [
        (
            "GitHub Actions",
            "https://token.actions.githubusercontent.com",
            "",
            "repo:acme@1234/app@5678:environment:production",
        ),
        (
            "Vercel",
            "",
            "https://oidc.vercel.com/acme",
            "owner:acme:project:storefront:environment:production",
        ),
        (
            "AWS",
            "",
            "https://abc12345-….tokens.sts.global.api.aws",
            "arn:aws:iam::123456789012:role/billing-worker",
        ),
        ("Google Cloud", "https://accounts.google.com", "", "112233445566778899000"),
        (
            "Polar CLI",
            settings.BASE_URL,
            "",
            f"Polar user UUID from polar auth identity --{cli_environment}",
        ),
        (
            "Custom OIDC",
            "",
            "https://oidc.example.com",
            "system:serviceaccount:billing:worker",
        ),
    ]
    with tag.div(
        classes="flex flex-wrap gap-2", role="group", aria_label="Provider presets"
    ):
        for label, issuer, issuer_example, subject_example in presets:
            with button(
                type="button",
                size="sm",
                data_issuer=issuer,
                data_audience=settings.BASE_URL if label == "Polar CLI" else "",
                data_issuer_example=issuer_example,
                data_subject_example=subject_example,
                _="""
                    on click
                        if #subject.placeholder is not my.dataset.subjectExample
                            set #issuer.value to my.dataset.issuer
                            set #issuer.placeholder to my.dataset.issuerExample
                            set #subject.value to ''
                            set #subject.placeholder to my.dataset.subjectExample
                        end
                        if my.dataset.audience is empty
                            set #audience.readOnly to false
                            set #issuer.readOnly to false
                        else
                            set #audience.value to my.dataset.audience
                            set #audience.readOnly to true
                            set #issuer.readOnly to true
                        end
                        if my.dataset.issuer is empty
                            call #issuer.focus()
                        else
                            call #subject.focus()
                        end
                """,
            ):
                text(label)


class ScopesField(forms.FormField):
    @contextlib.contextmanager
    def render(
        self,
        id: str,
        label: str,
        *,
        required: bool = False,
        description: str | None = None,
        value: Any | None = None,
        errors: list[ErrorDetails] | None = None,
    ) -> Generator[None]:
        with tag.fieldset():
            with tag.legend(classes="label"):
                text(label)
            for error in errors or []:
                with tag.div(classes="text-error"):
                    text(error["msg"])
            with tag.div(classes="grid grid-cols-1 md:grid-cols-2 gap-2 mt-2"):
                for scope in sorted(PLATFORM_WORKLOAD_SCOPES):
                    with tag.label(classes="flex items-center gap-2"):
                        with tag.input(
                            type="checkbox",
                            classes="checkbox checkbox-sm",
                            name=id,
                            value=scope,
                            checked=scope in (value or []),
                        ):
                            pass
                        text(scope)
        yield


class FederationPolicyForm(forms.BaseForm, PlatformFederationPolicyCreate):
    issuer: Issuer = Field(title="Issuer (iss)")
    audience: Claim = Field(title="Audience (aud)")
    subject: Claim = Field(title="Subject (sub)")
    scopes: Annotated[PlatformScopes, ScopesField()] = Field(
        title="Scopes (select at least one)"
    )
