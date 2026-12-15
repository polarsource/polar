from polar.models import Customer
from polar.models.reducer import ReducerKind
from polar.reducer.helpers import get_reducer_identities


class TestGetReducerIdentities:
    def test_uses_only_customer_id_for_credits(
        self, customer: Customer, customer_external_id: Customer
    ) -> None:
        assert get_reducer_identities(ReducerKind.usage, customer) == [
            (customer.id, None)
        ]
        assert get_reducer_identities(ReducerKind.credit, customer) == [
            (customer.id, None)
        ]

        assert get_reducer_identities(ReducerKind.usage, customer_external_id) == [
            (customer_external_id.id, None),
            (None, customer_external_id.external_id),
            (customer_external_id.id, customer_external_id.external_id),
        ]
        assert get_reducer_identities(ReducerKind.credit, customer_external_id) == [
            (customer_external_id.id, None)
        ]
