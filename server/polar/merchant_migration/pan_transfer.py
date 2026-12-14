"""The PAN transfer checklist: moving saved cards onto Polar's Stripe account.

Moving cards takes days (Stripe to Stripe) or weeks (any other vault), and the work
is split between the merchant, Polar Ops, Polar itself, Stripe, and the source
provider. So it's tracked as an ordered checklist: exactly one step is actionable
at a time, and completing it unblocks the next.

This module is the engine: the step templates, the persisted step state, and the
transitions. It holds no copy — titles and guidance live in the frontend, keyed by
`key`, so wording can change without a data migration.

Kept free of `polar.models` imports so the model layer can use `PanTransferStep`
as its column type.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import Field
from sqlalchemy import Dialect
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.types import TypeDecorator

from polar.exceptions import PolarRequestValidationError, ValidationError
from polar.kit.schemas import Schema
from polar.kit.utils import utc_now

from .errors import MerchantMigrationError


class PanTransferMethod(StrEnum):
    """How the cards reach Polar's Stripe account."""

    # Stripe to Stripe. Self-serve in the Stripe Dashboard, hours to 72h.
    pan_copy = "pan_copy"
    # Any other vault to Stripe. Coordinated with Stripe and the provider, weeks.
    pan_import = "pan_import"


class PanStepOwner(StrEnum):
    """Who moves a step forward."""

    merchant = "merchant"
    polar_ops = "polar_ops"
    polar_app = "polar_app"
    stripe = "stripe"
    provider = "provider"


class PanStepKind(StrEnum):
    """What the owner has to do, which is what the frontend renders."""

    # Nothing to click: Polar, Stripe or the provider is working.
    auto = "auto"
    # Fill in values we need before the next step can run.
    input = "input"
    # Acknowledge that something done elsewhere is finished.
    confirm = "confirm"


class PanStepStatus(StrEnum):
    blocked = "blocked"
    pending = "pending"
    in_progress = "in_progress"
    completed = "completed"


class PanStepActor(StrEnum):
    """Who is asking to move a step, which decides what they're allowed to move."""

    merchant = "merchant"
    ops = "ops"
    system = "system"


# Ops can unblock a merchant who is stuck, but never stands in for `polar_app`:
# those steps have side effects (creating payment methods, moving subscriptions)
# that completing the step would skip rather than perform.
_ACTOR_OWNERS: dict[PanStepActor, frozenset[PanStepOwner]] = {
    PanStepActor.merchant: frozenset({PanStepOwner.merchant}),
    PanStepActor.ops: frozenset(
        {
            PanStepOwner.merchant,
            PanStepOwner.polar_ops,
            PanStepOwner.stripe,
            PanStepOwner.provider,
        }
    ),
    PanStepActor.system: frozenset({PanStepOwner.polar_app}),
}

_ACTIONABLE = (PanStepStatus.pending, PanStepStatus.in_progress)

STEP_STRIPE_COPY = "stripe_copy"
STEP_VERIFY_CARDS = "verify_cards"
STEP_RESOLVE_UNCOVERED = "resolve_uncovered"
STEP_CUTOVER = "cutover"
STEP_MOVE_SUBSCRIPTIONS = "move_subscriptions"
STRIPE_MIGRATION_REQUEST_ID_INPUT = "stripe_migration_request_id"
STRIPE_MIGRATION_REQUEST_ID_PATTERN = re.compile(r"^migreq_[A-Za-z0-9_]+$")
MIGRATION_REQUEST_ID_SEARCH_PATTERN = re.compile(r"migreq_[A-Za-z0-9]+")
# Stripe gives a copy request one ID on each account, minted together. The
# leading characters encode when it was created, so both IDs carry the same
# time, give or take a tick, even though the account part and the tail differ.
_MIGRATION_REQUEST_ID_TIME_SLICE = slice(len("migreq_"), len("migreq_") + 6)
_MIGRATION_REQUEST_ID_TIME_TOLERANCE = 2
_BASE62 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"


def _migration_request_time(request_id: str) -> int | None:
    encoded = request_id[_MIGRATION_REQUEST_ID_TIME_SLICE]
    if (
        not request_id.startswith("migreq_")
        or len(encoded) < 6
        or any(char not in _BASE62 for char in encoded)
    ):
        return None
    value = 0
    for char in encoded:
        value = value * len(_BASE62) + _BASE62.index(char)
    return value


def matches_migration_request_id(
    steps: Sequence["PanTransferStep"], request_id: str
) -> bool:
    """Whether the merchant's copy request is the one ``request_id`` names, on
    either Stripe account."""
    created = _migration_request_time(request_id)
    if created is None:
        return False
    for step in steps:
        stored = step.inputs.get(STRIPE_MIGRATION_REQUEST_ID_INPUT)
        if stored is None:
            continue
        stored_created = _migration_request_time(stored)
        if (
            stored_created is not None
            and abs(stored_created - created) <= _MIGRATION_REQUEST_ID_TIME_TOLERANCE
        ):
            return True
    return False


def stored_migration_request_id(steps: Sequence["PanTransferStep"]) -> str | None:
    for step in steps:
        request_id = step.inputs.get(STRIPE_MIGRATION_REQUEST_ID_INPUT)
        if request_id is not None:
            return request_id
    return None


def stripe_mapping_applied(
    method: PanTransferMethod | None, steps: Sequence["PanTransferStep"]
) -> bool:
    return method == PanTransferMethod.pan_copy and any(
        step.key == STEP_STRIPE_COPY and step.status == PanStepStatus.completed
        for step in steps
    )


class PanTransferError(MerchantMigrationError): ...


class PanTransferNotStarted(PanTransferError):
    def __init__(self) -> None:
        super().__init__("The card transfer hasn't started yet.", 409)


class PanTransferAlreadyStarted(PanTransferError):
    def __init__(self) -> None:
        super().__init__("The card transfer has already started.", 409)


class PanTransferNotReady(PanTransferError):
    def __init__(self) -> None:
        super().__init__("Import the catalog before starting the card transfer.", 409)


class PanTransferUnavailable(PanTransferError):
    def __init__(self) -> None:
        super().__init__(
            "Card transfers aren't configured on this environment yet.", 409
        )


class ProviderCopyUnavailableInSandbox(PanTransferError):
    def __init__(self) -> None:
        super().__init__(
            "Lemon Squeezy only copies cards once per account, so card copies "
            "are only available in production. Move your cards there instead.",
            409,
        )


class PanStepNotFound(PanTransferError):
    def __init__(self, key: str) -> None:
        super().__init__(f"There is no `{key}` step in this card transfer.", 404)


class PanStepNotActionable(PanTransferError):
    def __init__(self, key: str) -> None:
        super().__init__(f"The `{key}` step isn't the one to act on right now.", 409)


class PanStepNotOwned(PanTransferError):
    def __init__(self, key: str, owner: PanStepOwner) -> None:
        super().__init__(f"The `{key}` step is completed by {owner.value}.", 403)


@dataclass(frozen=True)
class PanStepTemplate:
    key: str
    owner: PanStepOwner
    kind: PanStepKind
    required_inputs: tuple[str, ...] = ()
    optional_inputs: tuple[str, ...] = ()
    # Steps that only surface information Polar already holds. They complete the
    # moment they become current, so the merchant never waits on a no-op.
    auto_complete: bool = False

    @property
    def accepted_inputs(self) -> frozenset[str]:
        return frozenset(self.required_inputs) | frozenset(self.optional_inputs)


class PanTransferStep(Schema):
    """One checklist step, as persisted on `MerchantMigration.pan_transfer_steps`.

    The row is self-contained: owner and kind are copied off the template so both
    the stored JSONB and the API response can be read without resolving a
    template. The template stays authoritative for the rules that gate a
    transition (`auto_complete`, the accepted inputs), so a step whose key no
    longer has a template can't be completed.
    """

    key: str = Field(description="Stable identifier. The client keys its copy off it.")
    owner: PanStepOwner = Field(description="Who moves this step forward.")
    kind: PanStepKind = Field(
        description="What the owner does, so the client knows what to render."
    )
    status: PanStepStatus = Field(
        description="Where the step is. Only one step is actionable at a time."
    )
    inputs: dict[str, str] = Field(description="Values collected on this step.")
    note: str | None = Field(
        description=(
            "Free text from Polar Ops, shown to the merchant. How a weeks-long "
            "wait on Stripe or the provider gets explained without a support thread."
        )
    )
    expected_at: datetime | None = Field(
        description="When Ops expects this step to land."
    )
    started_at: datetime | None = Field(description="When the step became actionable.")
    completed_at: datetime | None = Field(description="When the step was completed.")
    completed_by: PanStepActor | None = Field(description="Who completed the step.")


class PanTransferStepsType(TypeDecorator[Any]):
    impl = JSONB
    cache_ok = True

    def compare_values(self, x: Any, y: Any) -> bool:
        return False  # Make sure all assignations are treated as changes, so SQLAlchemy flushes the column.

    def process_bind_param(self, value: Any, dialect: Dialect) -> Any:
        if value is None:
            return value
        return [
            step.model_dump(mode="json") if isinstance(step, PanTransferStep) else step
            for step in value
        ]

    def process_result_value(self, value: Any, dialect: Dialect) -> Any:
        if value is None:
            return value
        return [PanTransferStep.model_validate(step) for step in value]


# Stripe to Stripe. See Appendix B of the merchant-migrations design doc.
PAN_COPY_TEMPLATES: tuple[PanStepTemplate, ...] = (
    PanStepTemplate(
        key="share_destination_account",
        owner=PanStepOwner.polar_app,
        kind=PanStepKind.auto,
        auto_complete=True,
    ),
    PanStepTemplate(
        key="start_copy",
        owner=PanStepOwner.merchant,
        kind=PanStepKind.confirm,
        required_inputs=(STRIPE_MIGRATION_REQUEST_ID_INPUT,),
    ),
    PanStepTemplate(
        key="authorize_copy",
        owner=PanStepOwner.polar_ops,
        kind=PanStepKind.confirm,
    ),
    PanStepTemplate(
        key="stripe_copy",
        owner=PanStepOwner.stripe,
        kind=PanStepKind.auto,
    ),
    PanStepTemplate(
        key=STEP_VERIFY_CARDS,
        owner=PanStepOwner.polar_app,
        kind=PanStepKind.auto,
    ),
    PanStepTemplate(
        key=STEP_CUTOVER,
        owner=PanStepOwner.merchant,
        kind=PanStepKind.confirm,
    ),
    PanStepTemplate(
        key=STEP_MOVE_SUBSCRIPTIONS,
        owner=PanStepOwner.polar_app,
        kind=PanStepKind.auto,
    ),
)

# A provider that copies from its own Stripe account, like Lemon Squeezy. The
# merchant requests the copy there, and the provider shares the Stripe migration
# ID only once it starts, sometimes days later. Asking for the request first
# lets the merchant finish their part without the ID.
PROVIDER_COPY_TEMPLATES: tuple[PanStepTemplate, ...] = (
    PAN_COPY_TEMPLATES[0],
    PanStepTemplate(
        key="request_copy",
        owner=PanStepOwner.merchant,
        kind=PanStepKind.confirm,
    ),
    *PAN_COPY_TEMPLATES[1:],
)

# Any other vault to Stripe.
PAN_IMPORT_TEMPLATES: tuple[PanStepTemplate, ...] = (
    PanStepTemplate(
        key="open_stripe_request",
        owner=PanStepOwner.polar_ops,
        kind=PanStepKind.input,
        required_inputs=(STRIPE_MIGRATION_REQUEST_ID_INPUT,),
    ),
    PanStepTemplate(
        key="request_provider_export",
        owner=PanStepOwner.merchant,
        kind=PanStepKind.input,
        required_inputs=("provider_reference",),
        optional_inputs=("provider_contact",),
    ),
    PanStepTemplate(
        key="provider_export",
        owner=PanStepOwner.provider,
        kind=PanStepKind.auto,
    ),
    PanStepTemplate(
        key="map_customers",
        owner=PanStepOwner.polar_app,
        kind=PanStepKind.auto,
    ),
    PanStepTemplate(
        key="stripe_review",
        owner=PanStepOwner.stripe,
        kind=PanStepKind.auto,
    ),
    PanStepTemplate(
        key="approve_import",
        owner=PanStepOwner.polar_ops,
        kind=PanStepKind.confirm,
    ),
    PanStepTemplate(
        key="stripe_import",
        owner=PanStepOwner.stripe,
        kind=PanStepKind.auto,
    ),
    PanStepTemplate(
        key=STEP_VERIFY_CARDS,
        owner=PanStepOwner.polar_app,
        kind=PanStepKind.auto,
    ),
    PanStepTemplate(
        key=STEP_CUTOVER,
        owner=PanStepOwner.merchant,
        kind=PanStepKind.confirm,
    ),
    PanStepTemplate(
        key=STEP_MOVE_SUBSCRIPTIONS,
        owner=PanStepOwner.polar_app,
        kind=PanStepKind.auto,
    ),
)

_TEMPLATES: dict[PanTransferMethod, tuple[PanStepTemplate, ...]] = {
    PanTransferMethod.pan_copy: PAN_COPY_TEMPLATES,
    PanTransferMethod.pan_import: PAN_IMPORT_TEMPLATES,
}

_TEMPLATES_BY_KEY: dict[PanTransferMethod, dict[str, PanStepTemplate]] = {
    PanTransferMethod.pan_copy: {
        template.key: template for template in PROVIDER_COPY_TEMPLATES
    },
    PanTransferMethod.pan_import: {
        template.key: template for template in PAN_IMPORT_TEMPLATES
    },
}


def templates_for(method: PanTransferMethod) -> tuple[PanStepTemplate, ...]:
    return _TEMPLATES[method]


def _template(method: PanTransferMethod, key: str) -> PanStepTemplate:
    template = _TEMPLATES_BY_KEY[method].get(key)
    if template is None:
        raise PanStepNotFound(key)
    return template


def build(
    method: PanTransferMethod, *, provider_starts_copy: bool = False
) -> list[PanTransferStep]:
    """Instantiate a fresh checklist with only its first step actionable."""
    # Every field is set explicitly: this model is also an API response, and
    # ADR-0007 keeps output schemas free of defaults so the generated clients
    # don't mark always-present fields optional.
    steps = [
        PanTransferStep(
            key=template.key,
            owner=template.owner,
            kind=template.kind,
            status=PanStepStatus.blocked,
            inputs={},
            note=None,
            expected_at=None,
            started_at=None,
            completed_at=None,
            completed_by=None,
        )
        for template in (
            PROVIDER_COPY_TEMPLATES
            if method == PanTransferMethod.pan_copy and provider_starts_copy
            else templates_for(method)
        )
    ]
    return advance(method, steps)


def skip_to(
    method: PanTransferMethod,
    steps: list[PanTransferStep],
    key: str,
    *,
    note: str,
) -> list[PanTransferStep]:
    """Settle every step before `key` as done by Polar and make `key` current.

    For cards that are already on Polar: there is nothing to move, so no one
    should be asked to start, authorize or wait on a transfer.
    """
    _get(steps, key)
    for step in steps:
        if step.key == key:
            break
        if step.status == PanStepStatus.completed:
            continue
        if step.started_at is None:
            step.started_at = utc_now()
        step.note = note
        _settle(step, PanStepActor.system)
    return advance(method, steps)


def reaches_stripe_copy(steps: Sequence[PanTransferStep]) -> bool:
    """Whether the Stripe copy is the current step or still ahead of it, so its
    mapping can land now."""
    step = current(steps)
    keys = [candidate.key for candidate in steps]
    return (
        step is not None
        and STEP_STRIPE_COPY in keys
        and keys.index(step.key) <= keys.index(STEP_STRIPE_COPY)
    )


def catch_up_to_stripe_copy(
    method: PanTransferMethod,
    steps: list[PanTransferStep],
    *,
    request_id: str | None,
    note: str,
) -> list[PanTransferStep]:
    """Settle the steps before the Stripe copy once its mapping has arrived: the
    copy ran, whatever the checklist still waits on. The copy's request ID
    comes from the mapping's filename when the merchant never entered it."""
    if request_id is not None and stored_migration_request_id(steps) is None:
        templates = _TEMPLATES_BY_KEY[method]
        for step in steps:
            if step.key == STEP_STRIPE_COPY:
                break
            template = templates.get(step.key)
            if (
                template is not None
                and STRIPE_MIGRATION_REQUEST_ID_INPUT in template.required_inputs
            ):
                step.inputs = {
                    **step.inputs,
                    STRIPE_MIGRATION_REQUEST_ID_INPUT: request_id,
                }
    return skip_to(method, steps, STEP_STRIPE_COPY, note=note)


def current(steps: Sequence[PanTransferStep]) -> PanTransferStep | None:
    """The one step that can be acted on, or None once the checklist is done."""
    for step in steps:
        if step.status in _ACTIONABLE:
            return step
    return None


def current_ops_step(steps: Sequence[PanTransferStep]) -> PanTransferStep | None:
    step = current(steps)
    if step is not None and step.owner == PanStepOwner.polar_ops:
        return step
    return None


def _get(steps: Sequence[PanTransferStep], key: str) -> PanTransferStep:
    for step in steps:
        if step.key == key:
            return step
    raise PanStepNotFound(key)


def advance(
    method: PanTransferMethod, steps: list[PanTransferStep]
) -> list[PanTransferStep]:
    """Make the next unfinished step actionable, walking past auto-completing
    and retired keys."""
    templates = _TEMPLATES_BY_KEY[method]
    for step in steps:
        if step.status == PanStepStatus.completed:
            continue
        if step.status == PanStepStatus.blocked:
            step.status = PanStepStatus.pending
            step.started_at = utc_now()
        template = templates.get(step.key)
        # No template: the step left the checklist. Complete it so stored
        # migrations don't stall on a key Polar no longer asks anyone to do.
        if template is not None and not template.auto_complete:
            return steps
        _settle(step, PanStepActor.system)
    return steps


def _settle(step: PanTransferStep, actor: PanStepActor) -> None:
    step.status = PanStepStatus.completed
    step.completed_at = utc_now()
    step.completed_by = actor


def _validate_inputs(template: PanStepTemplate, inputs: dict[str, str]) -> None:
    errors: list[ValidationError] = [
        {
            "type": "extra_forbidden",
            "loc": ("body", "inputs", key),
            "msg": "This step doesn't accept this input.",
            "input": inputs[key],
        }
        for key in sorted(set(inputs) - template.accepted_inputs)
    ]
    errors += [
        {
            "type": "missing",
            "loc": ("body", "inputs", key),
            "msg": "This step needs this input.",
            "input": None,
        }
        for key in sorted(set(template.required_inputs) - set(inputs))
    ]
    stripe_migration_request_id = inputs.get(STRIPE_MIGRATION_REQUEST_ID_INPUT)
    if (
        stripe_migration_request_id is not None
        and STRIPE_MIGRATION_REQUEST_ID_PATTERN.fullmatch(stripe_migration_request_id)
        is None
    ):
        errors.append(
            {
                "type": "string_pattern_mismatch",
                "loc": ("body", "inputs", STRIPE_MIGRATION_REQUEST_ID_INPUT),
                "msg": (
                    "Must start with migreq_ followed by letters, numbers, "
                    "or underscores."
                ),
                "input": stripe_migration_request_id,
            }
        )
    if errors:
        raise PolarRequestValidationError(errors)


def complete(
    method: PanTransferMethod,
    steps: list[PanTransferStep],
    key: str,
    *,
    actor: PanStepActor,
    inputs: dict[str, str],
) -> list[PanTransferStep]:
    """Complete the current step and unblock whatever comes next.

    Raises rather than no-oping on a step that isn't current, so a stale client
    can't skip ahead or silently re-complete.
    """
    step = _get(steps, key)
    if step.status not in _ACTIONABLE:
        raise PanStepNotActionable(key)
    template = _TEMPLATES_BY_KEY[method].get(key)
    if template is None:
        _settle(step, PanStepActor.system)
        return advance(method, steps)
    if step.owner not in _ACTOR_OWNERS[actor]:
        raise PanStepNotOwned(key, step.owner)

    # Blank is the same as absent, so an untouched optional field doesn't get
    # stored and an all-whitespace required one still reads as missing.
    provided = {k: v.strip() for k, v in inputs.items() if v.strip()}
    _validate_inputs(template, provided)

    step.inputs = {**step.inputs, **provided}
    _settle(step, actor)
    return advance(method, steps)


def annotate(
    steps: list[PanTransferStep],
    key: str,
    *,
    note: str | None = None,
    expected_at: datetime | None = None,
    clear_expected_at: bool = False,
    in_progress: bool = False,
) -> list[PanTransferStep]:
    """Ops-only. Say what a step we're waiting on is doing and when it should land.

    This is what turns "Stripe" from a dead badge into an explanation the merchant
    can read without opening a support thread.
    """
    step = _get(steps, key)
    if step.status == PanStepStatus.completed:
        raise PanStepNotActionable(key)
    if note is not None:
        step.note = note or None
    if expected_at is not None:
        step.expected_at = expected_at
    elif clear_expected_at:
        # A date has no "empty" value the way a note does, so dropping one has to
        # be asked for: otherwise an ETA could be set but never taken back.
        step.expected_at = None
    if in_progress:
        if step.status != PanStepStatus.pending:
            raise PanStepNotActionable(key)
        step.status = PanStepStatus.in_progress
    return steps
