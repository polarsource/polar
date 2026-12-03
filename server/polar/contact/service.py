from polar.auth.turnstile import verify_turnstile
from polar.worker import enqueue_job

from .schemas import SalesContact, SalesContactCreate


class ContactService:
    async def submit_sales(
        self, sales_contact_create: SalesContactCreate, remote_ip: str | None
    ) -> None:
        await verify_turnstile(sales_contact_create.turnstile_token, remote_ip)
        sales_contact = SalesContact.model_validate(
            sales_contact_create.model_dump(exclude={"turnstile_token"})
        )
        enqueue_job(
            "contact.create_sales_thread", sales_contact.model_dump(mode="json")
        )


contact = ContactService()
