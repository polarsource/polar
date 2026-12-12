from sqlalchemy import select
from sqlalchemy.orm import selectinload

from polar.kit.services import ResourceServiceReader
from polar.kit.visibility import Visibility
from polar.models import Organization, Product
from polar.postgres import AsyncSession


class CustomerOrganizationService(ResourceServiceReader[Organization]):
    async def get_by_slug(
        self, session: AsyncSession, slug: str
    ) -> Organization | None:
        statement = (
            select(Organization)
            .where(
                Organization.can_authenticate,
                Organization.platform_id.is_(None),
            )
            .options(
                selectinload(
                    Organization.products.and_(
                        ~Product.is_deleted,
                        ~Product.is_archived,
                        Product.is_current,
                        Product.visibility == Visibility.public,
                    )
                ).options(
                    selectinload(Product.product_medias),
                )
            )
        )
        result = await session.execute(statement.where(Organization.slug == slug))
        organization = result.unique().scalar_one_or_none()
        if organization is not None:
            return organization

        result = await session.execute(
            statement.where(Organization.slug_history.contains([{"slug": slug}]))
        )
        return next(
            (
                organization
                for organization in result.unique().scalars()
                if organization.reserves_slug(slug)
            ),
            None,
        )


customer_organization = CustomerOrganizationService(Organization)
