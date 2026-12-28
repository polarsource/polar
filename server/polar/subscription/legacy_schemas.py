from pydantic import ConfigDict

from . import schemas


class SubscriptionCreateCustomer(schemas.SubscriptionCreateCustomer):
    """
    Create a subscription for an existing customer.
    """

    model_config = ConfigDict(extra="ignore")


class SubscriptionCreateExternalCustomer(schemas.SubscriptionCreateExternalCustomer):
    """
    Create a subscription for an existing customer identified by an external ID.
    """

    model_config = ConfigDict(extra="ignore")


SubscriptionCreate = SubscriptionCreateCustomer | SubscriptionCreateExternalCustomer
