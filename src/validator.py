"""Parse and restrict user SQL to read-only analytics queries."""

from __future__ import annotations

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError


ALLOWED_TABLES = frozenset(
    {
        "customers",
        "geolocation",
        "orders",
        "order_items",
        "order_payments",
        "order_reviews",
        "products",
        "sellers",
        "category_translation",
        "sales",
    }
)

ALLOWED_FUNCTIONS = frozenset(
    {
        "abs",
        "avg",
        "cast",
        "coalesce",
        "count",
        "date",
        "datetime",
        "dense_rank",
        "first_value",
        "ifnull",
        "instr",
        "julianday",
        "lag",
        "last_value",
        "lead",
        "length",
        "lower",
        "ltrim",
        "max",
        "min",
        "ntile",
        "nullif",
        "rank",
        "replace",
        "round",
        "row_number",
        "rtrim",
        "strftime",
        "substr",
        "substring",
        "sum",
        "time",
        "total",
        "trim",
        "typeof",
        "unicode",
        "upper",
    }
)

_FORBIDDEN_NODE_TYPES = frozenset(
    {
        "Alter",
        "Attach",
        "Command",
        "Commit",
        "Copy",
        "Create",
        "Delete",
        "Detach",
        "Drop",
        "Execute",
        "Grant",
        "Into",
        "LoadData",
        "Merge",
        "Pragma",
        "Revoke",
        "Rollback",
        "Set",
        "Transaction",
        "TruncateTable",
        "Update",
        "Use",
        "Values",
    }
)


class SQLValidationError(ValueError):
    """Raised when a query falls outside the supported read-only SQL subset."""


def validate_sql(
    sql: str,
    *,
    allowed_tables: frozenset[str] | set[str] | None = None,
) -> str:
    """Return normalized SQLite SQL after checking its statements, tables, and functions."""
    if not isinstance(sql, str) or not sql.strip():
        raise SQLValidationError("SQL must be a non-empty string.")
    table_allowlist = (
        ALLOWED_TABLES
        if allowed_tables is None
        else frozenset(table.casefold() for table in allowed_tables)
    )

    try:
        parsed = sqlglot.parse(sql, read="sqlite")
    except ParseError as error:
        raise SQLValidationError(f"Could not parse SQL: {error}") from error

    statements = [statement for statement in parsed if statement is not None]
    if len(statements) != 1:
        raise SQLValidationError("Exactly one SELECT statement is allowed.")

    statement = statements[0]
    if not isinstance(statement, (exp.Select, exp.SetOperation)):
        raise SQLValidationError("Only SELECT statements are allowed.")

    if statement.args.get("into") is not None:
        raise SQLValidationError("SELECT INTO is not allowed.")

    nodes = tuple(statement.walk())
    for node in nodes:
        if type(node).__name__ in _FORBIDDEN_NODE_TYPES:
            raise SQLValidationError(
                f"{type(node).__name__.upper()} operations are not allowed."
            )

    cte_names = {
        cte.args["alias"].this.name.casefold()
        for cte in statement.find_all(exp.CTE)
        if cte.args.get("alias") is not None
    }
    for table in statement.find_all(exp.Table):
        if not isinstance(table.this, exp.Identifier):
            raise SQLValidationError("Table-valued functions are not allowed.")
        if table.db or table.catalog:
            raise SQLValidationError("Qualified table names are not allowed.")
        name = table.name.casefold()
        if name.startswith("sqlite_"):
            raise SQLValidationError("SQLite system tables are not allowed.")
        if name not in table_allowlist and name not in cte_names:
            raise SQLValidationError(f"Table is not allowed: {table.name}")

    for function in statement.find_all(exp.Func):
        if isinstance(function, (exp.Case, exp.If)):
            continue
        if isinstance(function, (exp.Binary, exp.Unary)):
            continue
        if isinstance(function, exp.Anonymous):
            name = function.name.casefold()
        else:
            name = function.sql_name().casefold()
        if name not in ALLOWED_FUNCTIONS:
            raise SQLValidationError(f"Function is not allowed: {name}")

    return statement.sql(dialect="sqlite")
