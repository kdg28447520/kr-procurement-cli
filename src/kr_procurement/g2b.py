"""KONEPS (나라장터, G2B) clients: bid notices and award results.

Two official open-data services are wrapped:

``조달청_나라장터 입찰공고정보서비스``
    ``https://apis.data.go.kr/1230000/ad/BidPublicInfoService``
    Bid notices, split by business category (goods / service / construction / foreign).

``조달청_나라장터 낙찰정보서비스``
    ``https://apis.data.go.kr/1230000/as/ScsbidInfoService``
    Opening results: winner, awarded amount, award rate, number of participants.

The portal caps every date-based query at **7 days** (a change made on
2026-11-10, previously one month).  Asking for a longer range returns an error,
so :func:`iter_date_windows` splits the requested range into non-overlapping
7-day windows and the clients walk them in order.

All date and time values are Korea Standard Time (Asia/Seoul).
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, datetime, time, timedelta
from typing import Any, Literal

from .client import G2B_BASE_URL, ApiClient
from .models import Award, BidNotice

__all__ = [
    "AWARD_OPERATIONS",
    "CATEGORY_OPERATIONS",
    "G2BBidNoticeClient",
    "G2BAwardClient",
    "MAX_QUERY_WINDOW_DAYS",
    "iter_date_windows",
    "resolve_window",
]

#: The portal rejects date ranges longer than this for every operation.
MAX_QUERY_WINDOW_DAYS = 7

Category = Literal["goods", "service", "construction", "foreign"]

#: Bid-notice operations live under one service path, award operations under another.
BID_SERVICE_URL = f"{G2B_BASE_URL}/ad/BidPublicInfoService"
AWARD_SERVICE_URL = f"{G2B_BASE_URL}/as/ScsbidInfoService"

CATEGORY_OPERATIONS: dict[str, dict[str, str]] = {
    "goods": {
        "list": "getBidPblancListInfoThng",
        "search": "getBidPblancListInfoThngPPSSrch",
    },
    "service": {
        "list": "getBidPblancListInfoServc",
        "search": "getBidPblancListInfoServcPPSSrch",
    },
    "construction": {
        "list": "getBidPblancListInfoCnstwk",
        "search": "getBidPblancListInfoCnstwkPPSSrch",
    },
    "foreign": {
        "list": "getBidPblancListInfoFrgcpt",
        "search": "getBidPblancListInfoFrgcptPPSSrch",
    },
}

AWARD_OPERATIONS: dict[str, dict[str, str]] = {
    "goods": {
        "list": "getScsbidListSttusThng",
        "search": "getScsbidListSttusThngPPSSrch",
    },
    "service": {
        "list": "getScsbidListSttusServc",
        "search": "getScsbidListSttusServcPPSSrch",
    },
    "construction": {
        "list": "getScsbidListSttusCnstwk",
        "search": "getScsbidListSttusCnstwkPPSSrch",
    },
    "foreign": {
        "list": "getScsbidListSttusFrgcpt",
        "search": "getScsbidListSttusFrgcptPPSSrch",
    },
}

_INPUT_FORMATS = ("%Y-%m-%d", "%Y%m%d", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y%m%d%H%M")


def _coerce_datetime(value: str | date | datetime, *, end_of_day: bool = False) -> datetime:
    """Turn ``"2026-12-19"``, ``"20261219"`` or a date into a naive ``datetime``."""
    if isinstance(value, datetime):
        result = value
    elif isinstance(value, date):
        result = datetime.combine(value, time.min)
    else:
        text = str(value).strip()
        result = None
        for fmt in _INPUT_FORMATS:
            try:
                result = datetime.strptime(text, fmt)
                break
            except ValueError:
                continue
        if result is None:
            raise ValueError(
                f"Unrecognised date {value!r}. Use YYYY-MM-DD, YYYYMMDD or YYYY-MM-DD HH:MM."
            )
    if end_of_day:
        result = result.replace(hour=23, minute=59, second=0, microsecond=0)
    return result.replace(second=0, microsecond=0)


def resolve_window(
    start: str | date | datetime | None = None,
    end: str | date | datetime | None = None,
    *,
    days: int = 7,
    now: datetime | None = None,
) -> tuple[datetime, datetime]:
    """Resolve the requested period, filling in defaults.

    With neither bound, the period is the last ``days`` days up to now.  A
    date-only ``end`` covers that whole day.
    """
    current = (now or datetime.now()).replace(second=0, microsecond=0)
    end_dt = _coerce_datetime(end, end_of_day=True) if end is not None else current
    start_dt = _coerce_datetime(start) if start is not None else end_dt - timedelta(days=days)
    if start_dt > end_dt:
        raise ValueError(
            f"The start ({start_dt:%Y-%m-%d %H:%M}) is after the end ({end_dt:%Y-%m-%d %H:%M})."
        )
    return start_dt, end_dt


def iter_date_windows(
    start: datetime, end: datetime, *, max_days: int = MAX_QUERY_WINDOW_DAYS
) -> Iterator[tuple[datetime, datetime]]:
    """Split ``start``..``end`` into windows of at most ``max_days`` days.

    Windows never overlap, so walking them cannot report the same row twice
    because of the split:

    >>> first, last = datetime(2026, 1, 1), datetime(2026, 1, 20, 23, 59)
    >>> [(a.day, b.day) for a, b in iter_date_windows(first, last)]
    [(1, 7), (8, 14), (15, 20)]
    """
    if max_days < 1:
        raise ValueError("max_days must be at least 1")
    cursor = start
    step = timedelta(days=max_days)
    while cursor <= end:
        window_end = min(cursor + step - timedelta(minutes=1), end)
        yield cursor, window_end
        cursor = window_end + timedelta(minutes=1)


def _api_datetime(value: datetime) -> str:
    """Format a datetime the way the portal expects: ``YYYYMMDDHHMM``."""
    return value.strftime("%Y%m%d%H%M")


class _BaseG2BClient:
    """Shared bulk-fetch behaviour for both KONEPS services."""

    OPERATIONS: dict[str, dict[str, str]] = {}
    SERVICE_URL = G2B_BASE_URL

    def __init__(self, client: ApiClient | None = None) -> None:
        self.client = client or ApiClient()

    def _operation(self, category: str, *, search: bool) -> str:
        try:
            table = self.OPERATIONS[category]
        except KeyError:
            raise ValueError(
                f"Unknown category {category!r}. Choose one of: {', '.join(self.OPERATIONS)}."
            ) from None
        return table["search"] if search else table["list"]

    def _rows(
        self,
        operation: str,
        params: dict[str, Any],
        *,
        num_of_rows: int,
        max_rows: int | None,
    ) -> Iterator[dict[str, Any]]:
        for page in self.client.iter_pages(
            self.SERVICE_URL,
            operation,
            params,
            num_of_rows=num_of_rows,
            format_params={"type": "json"},
            max_rows=max_rows,
        ):
            yield from page.items

    def _windows(
        self,
        start: str | date | datetime | None,
        end: str | date | datetime | None,
        days: int,
        now: datetime | None,
    ) -> list[tuple[datetime, datetime]]:
        """Split the requested period into windows the portal accepts."""
        start_dt, end_dt = resolve_window(start, end, days=days, now=now)
        return list(iter_date_windows(start_dt, end_dt))


class G2BBidNoticeClient(_BaseG2BClient):
    """Query KONEPS bid notices (입찰공고)."""

    OPERATIONS = CATEGORY_OPERATIONS
    SERVICE_URL = BID_SERVICE_URL

    def iter_notices(
        self,
        *,
        category: Category | str = "goods",
        start: str | date | datetime | None = None,
        end: str | date | datetime | None = None,
        days: int = 7,
        keyword: str | None = None,
        agency: str | None = None,
        demand_agency: str | None = None,
        notice_no: str | None = None,
        industry: str | None = None,
        min_price: int | None = None,
        max_price: int | None = None,
        only_open: bool = False,
        num_of_rows: int = 100,
        max_rows: int | None = None,
        now: datetime | None = None,
    ) -> Iterator[BidNotice]:
        """Yield bid notices, newest query first.

        When ``notice_no`` is given the lookup uses the notice number directly
        (``inqryDiv=2``) and no date window is needed.  ``keyword`` and the other
        search filters switch to the portal's search-condition operation.
        """
        search = (
            any(
                value is not None
                for value in (keyword, agency, demand_agency, industry, min_price, max_price)
            )
            or only_open
        )
        operation = self._operation(category, search=search)

        if notice_no:
            params: dict[str, Any] = {"inqryDiv": "2", "bidNtceNo": notice_no}
            if search:
                params.update(
                    _search_params(
                        keyword, agency, demand_agency, industry, min_price, max_price, only_open
                    )
                )
            for row in self._rows(operation, params, num_of_rows=num_of_rows, max_rows=max_rows):
                yield BidNotice.from_api(row)
            return

        windows = self._windows(start, end, days, now)
        seen: set[tuple[str, str]] = set()
        emitted = 0
        for window_start, window_end in windows:
            params = {
                "inqryDiv": "1",
                "inqryBgnDt": _api_datetime(window_start),
                "inqryEndDt": _api_datetime(window_end),
            }
            if search:
                params.update(
                    _search_params(
                        keyword, agency, demand_agency, industry, min_price, max_price, only_open
                    )
                )
            remaining = None if max_rows is None else max_rows - emitted
            for row in self._rows(operation, params, num_of_rows=num_of_rows, max_rows=remaining):
                notice = BidNotice.from_api(row)
                if notice.key in seen:
                    continue
                seen.add(notice.key)
                yield notice
                emitted += 1
                if max_rows is not None and emitted >= max_rows:
                    return


class G2BAwardClient(_BaseG2BClient):
    """Query KONEPS opening and award results (개찰·낙찰)."""

    OPERATIONS = AWARD_OPERATIONS
    SERVICE_URL = AWARD_SERVICE_URL

    def iter_awards(
        self,
        *,
        category: Category | str = "goods",
        start: str | date | datetime | None = None,
        end: str | date | datetime | None = None,
        days: int = 7,
        keyword: str | None = None,
        demand_agency: str | None = None,
        notice_no: str | None = None,
        num_of_rows: int = 100,
        max_rows: int | None = None,
        now: datetime | None = None,
    ) -> Iterator[Award]:
        """Yield award results for the given period (or a single notice)."""
        search = any(value is not None for value in (keyword, demand_agency))
        operation = self._operation(category, search=search)

        if notice_no:
            params: dict[str, Any] = {"inqryDiv": "3", "bidNtceNo": notice_no}
            if keyword:
                params["bidNtceNm"] = keyword
            if demand_agency:
                params["dminsttNm"] = demand_agency
            for row in self._rows(operation, params, num_of_rows=num_of_rows, max_rows=max_rows):
                yield Award.from_api(row)
            return

        windows = self._windows(start, end, days, now)
        seen: set[tuple[str, str]] = set()
        emitted = 0
        for window_start, window_end in windows:
            params = {
                "inqryDiv": "1",
                "inqryBgnDt": _api_datetime(window_start),
                "inqryEndDt": _api_datetime(window_end),
            }
            if keyword:
                params["bidNtceNm"] = keyword
            if demand_agency:
                params["dminsttNm"] = demand_agency
            remaining = None if max_rows is None else max_rows - emitted
            for row in self._rows(operation, params, num_of_rows=num_of_rows, max_rows=remaining):
                award = Award.from_api(row)
                if award.key in seen:
                    continue
                seen.add(award.key)
                yield award
                emitted += 1
                if max_rows is not None and emitted >= max_rows:
                    return


def _search_params(
    keyword: str | None,
    agency: str | None,
    demand_agency: str | None,
    industry: str | None,
    min_price: int | None,
    max_price: int | None,
    only_open: bool,
) -> dict[str, Any]:
    """Parameters understood by the portal's search-condition operations."""
    params: dict[str, Any] = {}
    if keyword:
        params["bidNtceNm"] = keyword
    if agency:
        params["ntceInsttNm"] = agency
    if demand_agency:
        params["dminsttNm"] = demand_agency
    if industry:
        params["indstrytyNm"] = industry
    if min_price is not None:
        params["presmptPrceBgn"] = int(min_price)
    if max_price is not None:
        params["presmptPrceEnd"] = int(max_price)
    if only_open:
        params["bidClseExcpYn"] = "Y"
    return params
