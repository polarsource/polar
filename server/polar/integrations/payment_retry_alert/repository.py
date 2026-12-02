from polar.kit.repository import RepositoryBase
from polar.models import PaymentRetryAlertDecision


class PaymentRetryAlertDecisionRepository(RepositoryBase[PaymentRetryAlertDecision]):
    model = PaymentRetryAlertDecision

    async def get_by_alert_id(self, alert_id: str) -> PaymentRetryAlertDecision | None:
        statement = self.get_base_statement().where(
            PaymentRetryAlertDecision.alert_id == alert_id
        )
        return await self.get_one_or_none(statement)
