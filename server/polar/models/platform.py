from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from polar.kit.db.models import RecordModel


class Platform(RecordModel):
    __tablename__ = "platforms"

    name: Mapped[str] = mapped_column(String, nullable=False)

    @property
    def can_authenticate(self) -> bool:
        return not self.is_deleted
