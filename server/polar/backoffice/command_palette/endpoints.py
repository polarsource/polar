from collections.abc import Awaitable, Callable, Sequence
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import Depends, Query, Request
from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.orm import joinedload, selectinload
from tagflow import tag, text

from polar.customer.repository import CustomerRepository
from polar.models import Customer, Order, Organization, PayoutAccount, User
from polar.order.repository import OrderRepository
from polar.organization.repository import OrganizationRepository
from polar.payout_account.repository import PayoutAccountRepository
from polar.postgres import AsyncReadSession, get_db_read_session
from polar.product.repository import ProductRepository
from polar.subscription.repository import SubscriptionRepository
from polar.support_case.repository import SupportCaseRepository
from polar.user.repository import UserRepository

from .. import formatters
from ..components._command_palette import CommandPaletteSearchKind, command_palette_item
from ..routing import BackofficeRouter
from ..search import organization_ilike

router = BackofficeRouter()

_MIN_TEXT_LENGTH = 3
_RESULTS_PER_KIND = 4
_ORGANIZATIONS_PER_USER = 2

_OTHER_RECORDS: list[tuple[str, str, Any, str, str, Callable[[Any], str]]] = [
    (
        "Subscription",
        "repeat",
        SubscriptionRepository,
        "subscriptions:get",
        "id",
        lambda subscription: f"{_humanize(subscription.status)} subscription",
    ),
    ("Product", "package", ProductRepository, "products:get", "id", lambda p: p.name),
    (
        "Case",
        "life-buoy",
        SupportCaseRepository,
        "support_cases:detail",
        "case_id",
        lambda case: f"{_humanize(case.type)} case",
    ),
]


def _humanize(value: str) -> str:
    return value.replace("_", " ").capitalize()


def _date(value: datetime) -> str:
    return value.strftime("%b %-d, %Y")


def _organization_name(organization: Organization) -> str:
    return organization.name or organization.slug or str(organization.id)


def _organization_names(organizations: Sequence[Organization]) -> str:
    names = [_organization_name(o) for o in organizations]
    shown = ", ".join(names[:_ORGANIZATIONS_PER_USER])
    if len(names) > _ORGANIZATIONS_PER_USER:
        shown += f" +{len(names) - _ORGANIZATIONS_PER_USER}"
    return shown or "No organization"


def _heading(label: str) -> None:
    with tag.div(role="heading"):
        text(label)


def _render_organizations(
    request: Request, organizations: Sequence[Organization]
) -> None:
    if organizations:
        _heading("Organizations")
    for organization in organizations:
        command_palette_item(
            str(
                request.url_for("organizations:detail", organization_id=organization.id)
            ),
            "building-2",
            _organization_name(organization),
            organization.status.get_display_name(),
            details=(
                organization.slug,
                organization.email,
                organization.country,
                f"Signed up {_date(organization.created_at)}",
            ),
            force=True,
        )


async def _render_users(
    request: Request, session: AsyncReadSession, users: Sequence[User]
) -> None:
    if users:
        _heading("Users")
    organization_repository = OrganizationRepository.from_session(session)
    for user in users:
        organizations = await organization_repository.get_all_by_user(user.id)
        command_palette_item(
            str(request.url_for("users:get", id=user.id)),
            "users",
            user.email,
            f"Joined {_date(user.created_at)}",
            details=(user.full_name, _organization_names(organizations)),
            force=True,
        )


def _render_customers(request: Request, customers: Sequence[Customer]) -> None:
    if customers:
        _heading("Customers")
    for customer in customers:
        command_palette_item(
            str(request.url_for("customers:get", id=customer.id)),
            "contact",
            customer.email or customer.name or str(customer.id),
            f"Created {_date(customer.created_at)}",
            details=(
                customer.name if customer.email else None,
                f"Customer of {_organization_name(customer.organization)}",
            ),
            force=True,
        )


def _render_orders(request: Request, orders: Sequence[Order]) -> None:
    if orders:
        _heading("Orders")
    for order in orders:
        amount = formatters.currency(order.total_amount, order.currency)
        command_palette_item(
            str(request.url_for("orders:get", id=order.id)),
            "receipt",
            order.invoice_number or str(order.id),
            f"{amount} · {_humanize(order.status)}",
            details=(
                _date(order.created_at),
                order.customer.email or order.customer.name,
                _organization_name(order.organization),
            ),
            force=True,
        )


def _render_payout_accounts(
    request: Request, payout_accounts: Sequence[PayoutAccount]
) -> None:
    if payout_accounts:
        _heading("Payout accounts")
    for payout_account in payout_accounts:
        command_palette_item(
            str(request.url_for("payout_accounts:get", id=payout_account.id)),
            "landmark",
            payout_account.email or payout_account.stripe_id or str(payout_account.id),
            _humanize(payout_account.status),
            details=(
                payout_account.stripe_id if payout_account.email else None,
                payout_account.country,
                _organization_names(payout_account.organizations),
            ),
            force=True,
        )


async def _render_record(request: Request, session: AsyncReadSession, id: UUID) -> None:
    organization = await OrganizationRepository.from_session(session).get_by_id(
        id, include_blocked=True
    )
    if organization is not None:
        return _render_organizations(request, [organization])

    user = await UserRepository.from_session(session).get_by_id(id)
    if user is not None:
        return await _render_users(request, session, [user])

    customer = await CustomerRepository.from_session(session).get_by_id(
        id, include_deleted=True, options=(joinedload(Customer.organization),)
    )
    if customer is not None:
        return _render_customers(request, [customer])

    order = await OrderRepository.from_session(session).get_by_id(
        id, options=(joinedload(Order.customer), joinedload(Order.organization))
    )
    if order is not None:
        return _render_orders(request, [order])

    payout_account = await PayoutAccountRepository.from_session(session).get_by_id(
        id, include_deleted=True, options=(selectinload(PayoutAccount.organizations),)
    )
    if payout_account is not None:
        return _render_payout_accounts(request, [payout_account])

    for name, icon, repository, route, id_param, label in _OTHER_RECORDS:
        record = await repository.from_session(session).get_by_id(id)
        if record is not None:
            _heading(name)
            command_palette_item(
                str(request.url_for(route, **{id_param: id})),
                icon,
                label(record),
                f"Created {_date(record.created_at)}",
                force=True,
            )
            return None
    return None


async def _search_organizations(
    request: Request, session: AsyncReadSession, query: str
) -> None:
    repository = OrganizationRepository.from_session(session)
    _render_organizations(
        request,
        await repository.get_all(
            repository.get_base_statement()
            .where(organization_ilike(f"%{query}%"))
            .order_by(func.length(Organization.slug))
            .limit(_RESULTS_PER_KIND)
        ),
    )


async def _search_users(
    request: Request, session: AsyncReadSession, query: str
) -> None:
    repository = UserRepository.from_session(session)
    await _render_users(
        request,
        session,
        await repository.get_all(
            repository.get_base_statement()
            .where(User.email.icontains(query, autoescape=True))
            .limit(_RESULTS_PER_KIND)
        ),
    )


def _customer_match(query: str) -> ColumnElement[bool]:
    return or_(
        Customer.email.icontains(query, autoescape=True),
        Customer.name.icontains(query, autoescape=True),
    )


async def _search_customers(
    request: Request, session: AsyncReadSession, query: str
) -> None:
    repository = CustomerRepository.from_session(session)
    _render_customers(
        request,
        await repository.get_all(
            repository.get_base_statement()
            .where(_customer_match(query))
            .options(joinedload(Customer.organization))
            .limit(_RESULTS_PER_KIND)
        ),
    )


async def _search_orders(
    request: Request, session: AsyncReadSession, query: str
) -> None:
    repository = OrderRepository.from_session(session)
    _render_orders(
        request,
        await repository.get_all(
            repository.get_base_statement()
            .where(
                Order.customer_id.in_(select(Customer.id).where(_customer_match(query)))
            )
            .options(joinedload(Order.customer), joinedload(Order.organization))
            .order_by(Order.created_at.desc())
            .limit(_RESULTS_PER_KIND)
        ),
    )


async def _search_payout_accounts(
    request: Request, session: AsyncReadSession, query: str
) -> None:
    repository = PayoutAccountRepository.from_session(session)
    _render_payout_accounts(
        request,
        await repository.get_all(
            repository.get_base_statement()
            .where(
                or_(
                    PayoutAccount.email.icontains(query, autoescape=True),
                    PayoutAccount.stripe_id.icontains(query, autoescape=True),
                )
            )
            .options(selectinload(PayoutAccount.organizations))
            .order_by(PayoutAccount.created_at.desc())
            .limit(_RESULTS_PER_KIND)
        ),
    )


_TEXT_SEARCHES: dict[
    CommandPaletteSearchKind,
    Callable[[Request, AsyncReadSession, str], Awaitable[None]],
] = {
    CommandPaletteSearchKind.organizations: _search_organizations,
    CommandPaletteSearchKind.users: _search_users,
    CommandPaletteSearchKind.customers: _search_customers,
    CommandPaletteSearchKind.orders: _search_orders,
    CommandPaletteSearchKind.payout_accounts: _search_payout_accounts,
}


@router.get("/search/{kind}", name="command_palette:search")
async def search(
    request: Request,
    kind: CommandPaletteSearchKind,
    q: Annotated[str, Query()] = "",
    session: AsyncReadSession = Depends(get_db_read_session),
) -> None:
    query = q.strip()
    try:
        record_id = UUID(query)
    except ValueError:
        if kind in _TEXT_SEARCHES and len(query) >= _MIN_TEXT_LENGTH:
            await _TEXT_SEARCHES[kind](request, session, query)
        return

    if kind == CommandPaletteSearchKind.record:
        await _render_record(request, session, record_id)
