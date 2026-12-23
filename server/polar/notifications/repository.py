from collections.abc import Sequence

from sqlalchemy import or_

from polar.auth.models import AuthSubject, User
from polar.authz.repository import select_accessible_org_ids
from polar.kit.repository import RepositoryBase
from polar.models.notification import Notification


class NotificationRepository(RepositoryBase[Notification]):
    model = Notification

    async def list_readable(
        self, auth_subject: AuthSubject[User], *, limit: int
    ) -> Sequence[Notification]:
        statement = (
            self.get_base_statement()
            .where(
                Notification.user_id == auth_subject.subject.id,
                or_(
                    Notification.organization_id.is_(None),
                    Notification.organization_id.in_(
                        select_accessible_org_ids(auth_subject)
                    ),
                ),
            )
            .order_by(Notification.created_at.desc())
            .limit(limit)
        )
        return await self.get_all(statement)
