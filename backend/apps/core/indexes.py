from django.contrib.postgres.indexes import GinIndex, OpClass
from django.db.models.functions import Upper


def trigram(field: str, name: str, *, case_insensitive: bool = True) -> GinIndex:
    """A pg_trgm GIN index the planner uses for substring search.

    Django renders `icontains` as UPPER(col) LIKE UPPER('%term%'), so the index is on UPPER(col).
    Plain `contains` (case-sensitive LIKE) needs the bare column instead.
    """
    expression = Upper(field) if case_insensitive else field
    return GinIndex(OpClass(expression, name="gin_trgm_ops"), name=name)
