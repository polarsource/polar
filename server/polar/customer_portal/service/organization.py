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
                Organization.slug == slug,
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
        result = await session.execute(statement)
        return result.unique().scalar_one_or_none()


customer_organization = CustomerOrganizationService(Organization)
