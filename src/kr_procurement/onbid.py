"""Onbid (온비드) public-auction clients, run by Korea Asset Management Corp.

Two official open-data services are wrapped:

``한국자산관리공사_온비드 부동산 물건목록 조회서비스``
    ``https://apis.data.go.kr/B010003/OnbidRlstListSrvc2/getRlstCltrList2``

``한국자산관리공사_온비드 동산 물건목록 조회서비스``
    ``https://apis.data.go.kr/B010003/OnbidMvastListSrvc2/getMvastCltrList2``

Both list items that are **currently open for bidding or about to open**.  Items
that were awarded, failed or cancelled are not returned by these operations, so
this is a snapshot service rather than a history.

Two required parameters shape every query:

``prptDivCd`` (property type)
    A comma-separated list of codes, so several types can be fetched at once.

``pvctTrgtYn`` (private-contract eligible)
    A **single** value: ``N`` for competitive auction items, ``Y`` for items
    that may be sold by private contract.  Fetching everything takes two passes.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from datetime import date, datetime
from typing import Any, Literal

from .client import ONBID_BASE_URL, ApiClient
from .models import OnbidItem

__all__ = [
    "OnbidClient",
    "PRIVATE_CONTRACT_OPTIONS",
    "PROPERTY_TYPES",
    "STATUS_NAMES",
    "USAGE_MAJOR",
]

#: ``prptDivCd`` — property type codes (the portal's own Korean labels).
PROPERTY_TYPES: dict[str, str] = {
    "seized": "0007",  # 압류재산
    "general": "0005",  # 기타일반재산
    "state": "0010",  # 국유재산
    "public": "0002",  # 공유재산
    "obsolete": "0004",  # 불용품
    "financial": "0003",  # 금융기관 담보재산
    "trust": "0008",  # 수탁재산
}

#: ``pbctStatCd`` — auction status codes as returned by the item list.
STATUS_NAMES: dict[str, str] = {
    "0001": "입찰준비중",
    "0002": "입찰진행중",
    "0003": "입찰마감",
    "0009": "수의계약가능",
}

#: ``cltrUsgLclsCtgrNm`` — major usage categories, for real estate mostly.
USAGE_MAJOR: dict[str, str] = {
    "realestate": "부동산",
    "movable": "동산",
}

PRIVATE_CONTRACT_OPTIONS = ("N", "Y")

SERVICES: dict[str, tuple[str, str]] = {
    "realestate": ("OnbidRlstListSrvc2", "getRlstCltrList2"),
    "movable": ("OnbidMvastListSrvc2", "getMvastCltrList2"),
}


def _property_codes(values: Sequence[str] | str | None) -> str:
    """Accept codes, names or a mix, and return the comma-joined code list."""
    if values is None:
        codes = [PROPERTY_TYPES["seized"], PROPERTY_TYPES["general"]]
    elif isinstance(values, str):
        codes = [values]
    else:
        codes = list(values)
    resolved: list[str] = []
    for value in codes:
        text = str(value).strip()
        if not text:
            continue
        resolved.append(PROPERTY_TYPES.get(text.lower(), text))
    if not resolved:
        raise ValueError("At least one property type is required.")
    return ",".join(dict.fromkeys(resolved))


class OnbidClient:
    """Query Onbid auction items (부동산 or 동산)."""

    def __init__(self, client: ApiClient | None = None) -> None:
        self.client = client or ApiClient()

    def iter_items(
        self,
        *,
        kind: Literal["realestate", "movable"] | str = "realestate",
        property_types: Sequence[str] | str | None = None,
        private_contract: str = "N",
        disposal_method: str | None = "0001",
        usage_major: str | None = None,
        usage_middle: str | None = None,
        sido: str | None = None,
        sgg: str | None = None,
        emd: str | None = None,
        keyword: str | None = None,
        min_price: int | None = None,
        max_price: int | None = None,
        bid_start: str | date | datetime | None = None,
        bid_end: str | date | datetime | None = None,
        num_of_rows: int = 500,
        max_rows: int | None = None,
    ) -> Iterator[OnbidItem]:
        """Yield auction items matching the filters.

        ``private_contract`` is ``"N"`` (competitive bidding, the default) or
        ``"Y"`` (items that may be sold by private contract).  The API accepts
        only one value per call, so call this twice to get both.
        """
        try:
            service, operation = SERVICES[kind]
        except KeyError:
            raise ValueError(
                f"Unknown kind {kind!r}. Choose one of: {', '.join(SERVICES)}."
            ) from None

        private_contract = str(private_contract).strip().upper()
        if private_contract not in PRIVATE_CONTRACT_OPTIONS:
            raise ValueError("private_contract must be 'N' or 'Y'.")

        params: dict[str, Any] = {
            "prptDivCd": _property_codes(property_types),
            "pvctTrgtYn": private_contract,
        }
        if disposal_method:
            params["dspsMthodCd"] = str(disposal_method)
        if usage_major:
            params["cltrUsgLclsCtgrNm"] = usage_major
        if usage_middle:
            params["cltrUsgMclsCtgrNm"] = usage_middle
        if sido:
            params["lctnSdnm"] = sido
        if sgg:
            params["lctnSggnm"] = sgg
        if emd:
            params["lctnEmdNm"] = emd
        if keyword:
            params["onbidCltrNm"] = keyword
        if min_price is not None:
            params["lowstBidPrcStart"] = int(min_price)
        if max_price is not None:
            params["lowstBidPrcEnd"] = int(max_price)
        if bid_start is not None:
            params["bidPrdYmdStart"] = _compact_date(bid_start)
        if bid_end is not None:
            params["bidPrdYmdEnd"] = _compact_date(bid_end)

        seen: set[tuple[str, str]] = set()
        emitted = 0
        base_url = f"{ONBID_BASE_URL}/{service}"
        remaining = max_rows
        for page in self.client.iter_pages(
            base_url,
            operation,
            params,
            num_of_rows=num_of_rows,
            format_params={"resultType": "json"},
            max_rows=remaining,
        ):
            for row in page.items:
                item = OnbidItem.from_api(row)
                if item.key in seen:
                    continue
                seen.add(item.key)
                yield item
                emitted += 1
                if max_rows is not None and emitted >= max_rows:
                    return


def _compact_date(value: str | date | datetime) -> str:
    """Format a date as ``YYYYMMDD`` for the Onbid query parameters."""
    if isinstance(value, datetime):
        return value.strftime("%Y%m%d")
    if isinstance(value, date):
        return value.strftime("%Y%m%d")
    text = str(value).strip().replace("-", "").replace("/", "")
    if len(text) < 8 or not text[:8].isdigit():
        raise ValueError(f"Unrecognised date {value!r}. Use YYYY-MM-DD or YYYYMMDD.")
    return text[:8]
