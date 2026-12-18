"""Settings section with organization configuration."""

import contextlib
from collections.abc import Generator

from babel.dates import format_timedelta
from fastapi import Request
from tagflow import tag, text

from polar.config import settings
from polar.models import Organization
from polar.models.organization import CAPABILITY_METADATA, STATUS_CAPABILITIES

from .... import formatters
from ....components import button, card


class SettingsSection:
    """Render the settings section with configuration options."""

    def __init__(self, organization: Organization):
        self.org = organization

    @contextlib.contextmanager
    def render(self, request: Request) -> Generator[None]:
        """Render the settings section."""

        with tag.div(classes="space-y-6"):
            # Basic settings card
            with card(bordered=True):
                with tag.div(classes="flex items-center justify-between mb-4"):
                    with tag.h2(classes="text-lg font-bold"):
                        text("Basic Settings")
                    with button(
                        variant="secondary",
                        size="sm",
                        ghost=True,
                        hx_get=str(
                            request.url_for(
                                "organizations:edit", organization_id=self.org.id
                            )
                        ),
                        hx_target="#modal",
                    ):
                        text("Edit")

                with tag.div(classes="space-y-4"):
                    with tag.div(classes="grid grid-cols-2 gap-4"):
                        with tag.div():
                            with tag.div(classes="text-sm text-base-content/60 mb-1"):
                                text("Name")
                            with tag.div(classes="font-semibold"):
                                text(self.org.display_name)

                        with tag.div():
                            with tag.div(classes="text-sm text-base-content/60 mb-1"):
                                text("Slug")
                            with tag.div(classes="font-mono text-sm"):
                                text(self.org.slug or "—")

                    with tag.div():
                        with tag.div(classes="text-sm text-base-content/60 mb-1"):
                            text("Customer Invoice Prefix")
                        with tag.div(classes="font-mono text-sm"):
                            text(self.org.customer_invoice_prefix)

            # Order settings card
            with card(bordered=True):
                with tag.div(classes="flex items-center justify-between mb-4"):
                    with tag.h2(classes="text-lg font-bold"):
                        text("Order Settings")
                    with button(
                        variant="secondary",
                        size="sm",
                        ghost=True,
                        hx_get=str(
                            request.url_for(
                                "organizations:edit_order_settings",
                                organization_id=self.org.id,
                            )
                        ),
                        hx_target="#modal",
                    ):
                        text("Edit")

                with tag.div(classes="space-y-4"):
                    with tag.div():
                        with tag.div(classes="text-sm text-base-content/60 mb-1"):
                            text("Invoice Numbering")
                        with tag.div(classes="text-sm"):
                            invoice_numbering = self.org.order_settings.get(
                                "invoice_numbering", "organization"
                            )
                            numbering_label = (
                                "Organization-wide"
                                if invoice_numbering == "organization"
                                else "Per-customer"
                            )
                            text(numbering_label)

            # Checkout settings card
            with card(bordered=True):
                with tag.div(classes="flex items-center justify-between mb-4"):
                    with tag.h2(classes="text-lg font-bold"):
                        text("Checkout Settings")
                    with button(
                        variant="secondary",
                        size="sm",
                        ghost=True,
                        hx_get=str(
                            request.url_for(
                                "organizations:edit_checkout_settings",
                                organization_id=self.org.id,
                            )
                        ),
                        hx_target="#modal",
                    ):
                        text("Edit")

                with tag.div(classes="space-y-2"):
                    require_3ds = self.org.checkout_require_3ds

                    with tag.div(classes="flex items-center gap-2"):
                        # Status indicator
                        status_class = "bg-success" if require_3ds else "bg-base-300"
                        with tag.div(classes=f"w-2 h-2 rounded-full {status_class}"):
                            pass
                        with tag.div(classes="text-sm"):
                            text("Require 3DS")
                        with tag.div(classes="text-xs text-base-content/60 ml-auto"):
                            text("Enabled" if require_3ds else "Disabled")

            with card(bordered=True):
                with tag.div(classes="flex items-center justify-between mb-4"):
                    with tag.h2(classes="text-lg font-bold"):
                        text("Dispute Settings")
                    with button(
                        variant="secondary",
                        size="sm",
                        ghost=True,
                        hx_get=str(
                            request.url_for(
                                "organizations:edit_dispute_settings",
                                organization_id=self.org.id,
                            )
                        ),
                        hx_target="#modal",
                    ):
                        text("Edit")

                refund_limit = self.org.alert_refund_up_to_amount
                with tag.div(classes="pb-4 mb-4 border-b border-base-200"):
                    with tag.div(
                        classes="text-xs font-semibold uppercase tracking-wide text-info mb-1"
                    ):
                        text("1 · Before a chargeback")
                    with tag.div(classes="flex justify-between items-baseline"):
                        with tag.div(classes="text-sm"):
                            text("Refund ChargebackStop alerts up to")
                        with tag.div(classes="font-semibold"):
                            if refund_limit is None:
                                text(
                                    f"{formatters.currency(settings.CHARGEBACK_STOP_ALERT_REFUND_UP_TO, 'usd')} (global)"
                                )
                            else:
                                text(formatters.currency(refund_limit, "usd"))
                    with tag.div(classes="text-xs text-base-content/60 mt-1"):
                        text(
                            "The bank warns us first. Refunding stops the chargeback: "
                            "no fee, no hit to the dispute ratio."
                        )

                threshold = self.org.dispute_auto_accept_below_amount
                with tag.div():
                    with tag.div(
                        classes="text-xs font-semibold uppercase tracking-wide text-warning mb-1"
                    ):
                        text("2 · After a chargeback")
                    with tag.div(classes="flex justify-between items-baseline"):
                        with tag.div(classes="text-sm"):
                            text("Accept disputes without fighting below")
                        with tag.div(classes="font-semibold"):
                            if threshold is None:
                                text("Off")
                            elif not self.org.is_dispute_auto_accept_enabled:
                                text(
                                    f"{formatters.currency(threshold, 'usd')} (flag off)"
                                )
                            else:
                                text(formatters.currency(threshold, "usd"))
                    with tag.div(classes="text-xs text-base-content/60 mt-1"):
                        text(
                            "The chargeback already happened. Below this amount we accept "
                            "it instead of sending evidence. Set by the merchant."
                        )

            with card(bordered=True):
                with tag.div(classes="flex items-center justify-between mb-4"):
                    with tag.h2(classes="text-lg font-bold"):
                        text("Catalog Limits")
                    with button(
                        variant="secondary",
                        size="sm",
                        ghost=True,
                        hx_get=str(
                            request.url_for(
                                "organizations:edit_catalog_limits",
                                organization_id=self.org.id,
                            )
                        ),
                        hx_target="#modal",
                    ):
                        text("Edit")
                with tag.div(classes="space-y-2"):
                    with tag.div():
                        text(f"Products: {self.org.products_limit}")
                    with tag.div():
                        text(f"Benefits: {self.org.benefits_limit}")

            # Rate limit group card
            with card(bordered=True):
                with tag.div(classes="flex items-center justify-between mb-4"):
                    with tag.h2(classes="text-lg font-bold"):
                        text("Rate Limit Group")
                    with button(
                        variant="secondary",
                        size="sm",
                        ghost=True,
                        hx_get=str(
                            request.url_for(
                                "organizations:edit_rate_limit_group",
                                organization_id=self.org.id,
                            )
                        ),
                        hx_target="#modal",
                    ):
                        text("Edit")

                with tag.div(classes="space-y-4"):
                    with tag.div():
                        with tag.div(classes="text-sm text-base-content/60 mb-1"):
                            text("Group")
                        with tag.div(classes="text-sm"):
                            text(self.org.rate_limit_group.value.title())

            # Account settings card
            with card(bordered=True):
                with tag.div(classes="flex items-center justify-between mb-4"):
                    with tag.h2(classes="text-lg font-bold"):
                        text("Account Settings")
                    with button(
                        variant="secondary",
                        size="sm",
                        ghost=True,
                        hx_get=str(
                            request.url_for(
                                "organizations:edit_account_settings",
                                organization_id=self.org.id,
                            )
                        ),
                        hx_target="#modal",
                    ):
                        text("Edit")

                with tag.div(classes="space-y-4"):
                    with tag.div():
                        with tag.div(classes="text-sm text-base-content/60 mb-1"):
                            text("Payout Transaction Delay")
                        with tag.div(classes="font-semibold"):
                            text(
                                format_timedelta(
                                    self.org.account.payout_transaction_delay
                                )
                            )

            # Feature flags card
            with card(bordered=True):
                with tag.div(classes="flex items-center justify-between mb-4"):
                    with tag.h2(classes="text-lg font-bold"):
                        text("Feature Flags")
                    with button(
                        variant="secondary",
                        size="sm",
                        ghost=True,
                        hx_get=str(
                            request.url_for(
                                "organizations:edit_features",
                                organization_id=self.org.id,
                            )
                        ),
                        hx_target="#modal",
                    ):
                        text("Edit")

                with tag.div(classes="space-y-2"):
                    # Import OrganizationFeatureSettings to iterate over feature flags
                    from polar.organization.schemas import OrganizationFeatureSettings

                    feature_settings = self.org.feature_settings or {}
                    if feature_settings:
                        for (
                            field_name,
                            field_info,
                        ) in OrganizationFeatureSettings.model_fields.items():
                            if field_info.annotation is not bool:
                                continue
                            enabled = feature_settings.get(field_name, False)
                            label = field_name.replace("_", " ").title()

                            with tag.div(classes="flex items-center gap-2"):
                                # Status indicator
                                status_class = (
                                    "bg-success" if enabled else "bg-base-300"
                                )
                                with tag.div(
                                    classes=f"w-2 h-2 rounded-full {status_class}"
                                ):
                                    pass
                                with tag.div(classes="text-sm"):
                                    text(label)
                                with tag.div(
                                    classes="text-xs text-base-content/60 ml-auto"
                                ):
                                    text("Enabled" if enabled else "Disabled")
                    else:
                        with tag.div(
                            classes="text-sm text-base-content/60 text-center py-4"
                        ):
                            text("No feature flags configured")

            # Organization details card
            with card(bordered=True):
                with tag.div(classes="flex items-center justify-between mb-4"):
                    with tag.h2(classes="text-lg font-bold"):
                        text("Organization Details")
                    with button(
                        variant="secondary",
                        size="sm",
                        ghost=True,
                        hx_get=str(
                            request.url_for(
                                "organizations:edit_details",
                                organization_id=self.org.id,
                            )
                        ),
                        hx_target="#modal",
                    ):
                        text("Edit")

                with tag.div(classes="space-y-4"):
                    # Website
                    if self.org.website:
                        with tag.div():
                            with tag.div(classes="text-sm font-semibold mb-2"):
                                text("Website")
                            with tag.div(classes="text-sm text-base-content/80"):
                                with tag.a(
                                    href=str(self.org.website),
                                    target="_blank",
                                    rel="noopener noreferrer",
                                    classes="link link-primary",
                                ):
                                    text(str(self.org.website))

                    # Email
                    with tag.div():
                        with tag.div(classes="text-sm font-semibold mb-2"):
                            text("Email")
                        with tag.div(classes="text-sm text-base-content/80"):
                            text(self.org.email or "Not set")

                    if hasattr(self.org, "details") and self.org.details:
                        details = self.org.details

                        if details.get("about"):
                            with tag.div():
                                with tag.div(classes="text-sm font-semibold mb-2"):
                                    text("About")
                                with tag.div(
                                    classes="text-sm text-base-content/80 whitespace-pre-wrap"
                                ):
                                    text(details["about"])

                        if details.get("product_description"):
                            with tag.div():
                                with tag.div(classes="text-sm font-semibold mb-2"):
                                    text("Product Description")
                                with tag.div(
                                    classes="text-sm text-base-content/80 whitespace-pre-wrap"
                                ):
                                    text(details["product_description"])

                        if details.get("selling_categories"):
                            with tag.div():
                                with tag.div(classes="text-sm font-semibold mb-2"):
                                    text("Selling Categories")
                                with tag.ul(
                                    classes="text-sm text-base-content/80 list-disc list-inside"
                                ):
                                    for category in details.get(
                                        "selling_categories", []
                                    ):
                                        with tag.li():
                                            text(category)

                        if details.get("pricing_models"):
                            with tag.div():
                                with tag.div(classes="text-sm font-semibold mb-2"):
                                    text("Pricing Models")
                                with tag.ul(
                                    classes="text-sm text-base-content/80 list-disc list-inside"
                                ):
                                    for model in details.get("pricing_models", []):
                                        with tag.li():
                                            text(model)

                        if details.get("intended_use"):
                            with tag.div():
                                with tag.div(classes="text-sm font-semibold mb-2"):
                                    text("Intended Use")
                                with tag.div(
                                    classes="text-sm text-base-content/80 whitespace-pre-wrap"
                                ):
                                    text(details["intended_use"])
                    else:
                        with tag.div(
                            classes="text-sm text-base-content/60 text-center py-4"
                        ):
                            text("No details provided")

            # Capabilities card
            with card(bordered=True):
                with tag.div(classes="flex items-center justify-between mb-4"):
                    with tag.h2(classes="text-lg font-bold"):
                        text("Capabilities")

                current_caps = self.org.capabilities
                status_defaults = STATUS_CAPABILITIES[self.org.status]

                with tag.div(classes="space-y-3"):
                    for capability_key, (
                        label,
                        description,
                    ) in CAPABILITY_METADATA.items():
                        enabled = current_caps[capability_key]
                        default_value = status_defaults[capability_key]
                        is_overridden = enabled != default_value
                        target_value = not enabled
                        modal_url = str(
                            request.url_for(
                                "organizations:set_capability",
                                organization_id=self.org.id,
                                capability=capability_key,
                            ).include_query_params(
                                value="true" if target_value else "false"
                            )
                        )

                        with tag.div(classes="flex items-center justify-between gap-4"):
                            with tag.div(classes="flex-1"):
                                with tag.div(
                                    classes=(
                                        "flex items-center gap-2 font-semibold text-sm"
                                    )
                                ):
                                    status_dot = (
                                        "bg-success" if enabled else "bg-base-300"
                                    )
                                    with tag.div(
                                        classes=f"w-2 h-2 rounded-full {status_dot}"
                                    ):
                                        pass
                                    text(label)
                                    if is_overridden:
                                        with tag.span(
                                            classes="badge badge-ghost badge-sm ml-1"
                                        ):
                                            text("overridden")
                                with tag.div(
                                    classes="text-xs text-base-content/60 mt-1"
                                ):
                                    text(description)

                            with button(
                                variant="warning" if enabled else "secondary",
                                size="sm",
                                ghost=True,
                                hx_get=modal_url,
                                hx_target="#modal",
                            ):
                                text("Disable" if enabled else "Enable")

            # Danger zone card
            with card(bordered=True, classes="border-error/20 bg-error/5"):
                with tag.h2(classes="text-lg font-bold mb-4 text-error"):
                    text("Danger Zone")

                with tag.div(classes="space-y-3"):
                    # Delete Organization
                    with tag.div(classes="flex items-center justify-between"):
                        with tag.div():
                            with tag.div(classes="font-semibold text-sm"):
                                text("Delete Organization")
                            with tag.div(classes="text-xs text-base-content/60"):
                                text(
                                    "Permanently delete this organization and all associated data"
                                )

                        with button(
                            variant="error",
                            size="sm",
                            outline=True,
                            hx_get=str(
                                request.url_for(
                                    "organizations:delete_dialog",
                                    organization_id=self.org.id,
                                )
                            ),
                            hx_target="#modal",
                        ):
                            text("Delete")

            yield


__all__ = ["SettingsSection"]
