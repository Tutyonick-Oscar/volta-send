"""
Case and accent insensitive search, portable between PostgreSQL and SQLite.

Both databases expose a SQL function UNACCENT(text):
  - PostgreSQL: the `unaccent` extension (core migration 0004);
  - SQLite: a Python function registered on every new connection (see signals).
Queries compare LOWER(UNACCENT(column)) with the normalized term.
"""
import unicodedata
from functools import reduce
from operator import or_

from django.db.models import CharField, F, Func, Q, QuerySet
from django.db.models.functions import Lower
from django.db.models.lookups import Contains, StartsWith


def strip_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def normalize_term(term: str | None) -> str:
    """'  #GoldénHour ' -> 'goldenhour'. The # and @ prefixes are ignored."""
    return strip_accents((term or "").strip().lstrip("#@").strip()).lower()


class Unaccent(Func):
    function = "UNACCENT"
    output_field = CharField()


def _folded(field: str):
    return Lower(Unaccent(F(field)))


def search(qs: QuerySet, fields: list[str], term: str, *, prefix: bool = False) -> QuerySet:
    """Rows where one of `fields` contains (or starts with) the normalized term."""
    term = normalize_term(term)
    if not term:
        return qs.none()
    lookup = StartsWith if prefix else Contains
    condition = reduce(or_, (Q(lookup(_folded(field), term)) for field in fields))
    qs = qs.filter(condition)
    # fields through a to-many relation may duplicate rows
    return qs.distinct() if any("__" in f for f in fields) else qs


def sqlite_unaccent(value):
    return strip_accents(value) if isinstance(value, str) else value
