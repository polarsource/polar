from sqlalchemy import Column, ColumnElement, Index, SQLColumnExpression, func, literal

# The index ignores punctuation across providers. Callers must still check
# the exact local part using the rules for the mailbox's domain.
EMAIL_LOOKUP_IGNORED_CHARS = ".-_"


def email_lookup_index(name: str, column_name: str) -> Index:
    return Index(name, *email_lookup_expressions(Column(column_name)))


def email_local_part(column: SQLColumnExpression[str | None]) -> ColumnElement[str]:
    # Keep index expressions identical even in generic prepared plans.
    first = literal(1, literal_execute=True)
    local = func.split_part(
        func.lower(column), literal("@", literal_execute=True), first
    )
    return func.split_part(local, literal("+", literal_execute=True), first)


def email_lookup_expressions(
    column: SQLColumnExpression[str | None],
) -> tuple[ColumnElement[str], ColumnElement[str]]:
    return (
        func.translate(
            email_local_part(column),
            literal(EMAIL_LOOKUP_IGNORED_CHARS, literal_execute=True),
            literal("", literal_execute=True),
        ),
        func.split_part(
            func.lower(column),
            literal("@", literal_execute=True),
            literal(2, literal_execute=True),
        ),
    )
