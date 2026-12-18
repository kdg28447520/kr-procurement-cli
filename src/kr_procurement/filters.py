"""Local filtering of records once they arrive from the API.

The portal offers keyword and agency search conditions, but not everything a
typical workflow needs (a closing-time window, exclusion keywords, an amount
band across differently named fields).  Doing those locally keeps the request
count low and works the same for notices, awards and auction items.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, TypeVar

__all__ = ["RecordFilter", "record_amount", "record_deadline", "record_text"]

T = TypeVar("T")

TEXT_ATTRS = (
    "title",
    "name",
    "agency",
    "demand_agency",
    "winner",
    "usage_major",
    "usage_middle",
    "usage_sub",
    "product_class",
    "industry",
)
REGION_ATTRS = ("region_limit", "address_sido", "address_sgg", "address_emd")
AMOUNT_ATTRS = (
    "estimated_price",
    "budget_amount",
    "min_bid_price",
    "bid_amount",
    "appraisal_amount",
)
DEADLINE_ATTRS = ("bid_close_dt", "bid_end_dt")


def _values(record: Any, names: Sequence[str]) -> list[str]:
    out: list[str] = []
    for name in names:
        value = getattr(record, name, None)
        if isinstance(value, str) and value.strip():
            out.append(value.strip())
    return out


def record_text(record: Any) -> str:
    """All searchable text of a record, lower-cased."""
    return " ".join(_values(record, TEXT_ATTRS)).casefold()


def record_amount(record: Any) -> int | None:
    """The first amount field present on the record."""
    for name in AMOUNT_ATTRS:
        value = getattr(record, name, None)
        if isinstance(value, (int, float)):
            return int(value)
    return None


def record_deadline(record: Any) -> datetime | None:
    """The bid closing time, whichever field this record type uses."""
    for name in DEADLINE_ATTRS:
        value = getattr(record, name, None)
        if isinstance(value, datetime):
            return value
    return None


def _any_contains(haystack: str, needles: Sequence[str]) -> bool:
    return any(needle.casefold() in haystack for needle in needles)


@dataclass(slots=True)
class RecordFilter:
    """Declarative filter applied to notices, awards, or auction items.

    >>> from kr_procurement.models import BidNotice
    >>> notice = BidNotice(notice_no="R26BK0000001", title="Office chairs", estimated_price=1)
    >>> RecordFilter(keywords=["chair"]).matches(notice)
    True
    """

    keywords: Sequence[str] = ()
    exclude_keywords: Sequence[str] = ()
    agencies: Sequence[str] = ()
    regions: Sequence[str] = ()
    min_amount: int | None = None
    max_amount: int | None = None
    closing_within_hours: float | None = None
    include_closed: bool = True
    now: datetime | None = None

    def __post_init__(self) -> None:
        self.keywords = tuple(k for k in (self.keywords or ()) if k)
        self.exclude_keywords = tuple(k for k in (self.exclude_keywords or ()) if k)
        self.agencies = tuple(k for k in (self.agencies or ()) if k)
        self.regions = tuple(k for k in (self.regions or ()) if k)
        if (
            self.min_amount is not None
            and self.max_amount is not None
            and self.min_amount > self.max_amount
        ):
            raise ValueError("min_amount is greater than max_amount")

    def matches(self, record: Any) -> bool:
        text = record_text(record)

        if self.keywords and not _any_contains(text, self.keywords):
            return False
        if self.exclude_keywords and _any_contains(text, self.exclude_keywords):
            return False
        if self.agencies:
            agency_text = " ".join(_values(record, ("agency", "demand_agency"))).casefold()
            if not _any_contains(agency_text, self.agencies):
                return False
        if self.regions:
            region_text = " ".join(_values(record, REGION_ATTRS)).casefold()
            if not _any_contains(region_text, self.regions):
                return False

        if self.min_amount is not None or self.max_amount is not None:
            amount = record_amount(record)
            if amount is None:
                return False
            if self.min_amount is not None and amount < self.min_amount:
                return False
            if self.max_amount is not None and amount > self.max_amount:
                return False

        if self.closing_within_hours is not None or not self.include_closed:
            deadline = record_deadline(record)
            if deadline is None:
                return False
            current = self.now or datetime.now()
            if self.closing_within_hours is not None:
                horizon = current + timedelta(hours=float(self.closing_within_hours))
                if not (current <= deadline <= horizon):
                    return False
            elif deadline < current:
                return False

        return True

    def apply(self, records: Iterable[T]) -> Iterator[T]:
        """Yield the records that pass this filter."""
        for record in records:
            if self.matches(record):
                yield record

    def describe(self) -> str:
        """One-line summary, for logs and the CLI footer."""
        parts: list[str] = []
        if self.keywords:
            parts.append("keyword=" + "|".join(self.keywords))
        if self.exclude_keywords:
            parts.append("exclude=" + "|".join(self.exclude_keywords))
        if self.agencies:
            parts.append("agency=" + "|".join(self.agencies))
        if self.regions:
            parts.append("region=" + "|".join(self.regions))
        if self.min_amount is not None or self.max_amount is not None:
            parts.append(f"amount={self.min_amount or 0}..{self.max_amount or 'inf'}")
        if self.closing_within_hours is not None:
            parts.append(f"closing_within={self.closing_within_hours:g}h")
        elif not self.include_closed:
            parts.append("open_only")
        return ", ".join(parts) if parts else "no filter"
