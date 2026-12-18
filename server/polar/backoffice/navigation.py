from .components import navigation


def _item(
    label: str, route: str, icon: str, prefix: str | None = None
) -> navigation.NavigationItem:
    return navigation.NavigationItem(
        label,
        f"{route}:list",
        active_route_name_prefix=prefix or f"{route}:",
        icon=icon,
    )


NAVIGATION = [
    navigation.NavigationItem(
        "Merchants",
        [
            _item("Organizations", "organizations", "building-2", "organizations"),
            _item("Users", "users", "users"),
            _item("Payout Accounts", "payout_accounts", "landmark"),
            _item("Migrations", "merchant_migrations", "arrow-right-left"),
        ],
    ),
    navigation.NavigationItem(
        "Support",
        [
            navigation.NavigationItem("Appeals", "support_cases:appeals", icon="scale"),
            navigation.NavigationItem(
                "Disputes", "support_cases:disputes", icon="shield-alert"
            ),
            _item("Feedback", "feedbacks", "message-square"),
        ],
    ),
    navigation.NavigationItem(
        "Sales",
        [
            _item("Orders", "orders", "receipt"),
            _item("Subscriptions", "subscriptions", "repeat"),
            _item("Customers", "customers", "contact"),
            _item("Payouts", "payouts", "banknote"),
        ],
    ),
    navigation.NavigationItem(
        "Catalog",
        [
            _item("Products", "products", "package"),
            _item("Benefits", "benefits", "gift"),
            _item("Files", "files", "file"),
        ],
    ),
    navigation.NavigationItem(
        "System",
        [
            _item("Email Logs", "email_logs", "mail"),
            _item("External Events", "external_events", "radio"),
            _item("Platforms", "platforms", "layers"),
            _item("Tasks", "tasks", "list-checks"),
            _item("Webhooks", "webhooks", "webhook"),
        ],
    ),
]
