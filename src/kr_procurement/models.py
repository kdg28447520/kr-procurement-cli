"""Typed records returned by the clients.

Every record keeps the parsed fields a caller normally needs plus the untouched
API row in ``raw``, so nothing is lost when the schema changes.

The Korean public procurement APIs return most numbers and dates as strings
(``"202609291000"``, ``"86,883,370"``).  The helpers at the top of this module
normalise them once, and every record exposes real ``int``/``datetime`` values.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

#: Years at or above this value are sentinels, not real dates (the Onbid API
#: uses ``299901021000`` for "no schedule yet").
SENTINEL_YEAR = 2900

_DATE_FORMATS = (
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%d",
    "%Y%m%d%H%M%S",
    "%Y%m%d%H%M",
    "%Y%m%d",
)


def parse_amount(value: Any) -> int | None:
    """Parse ``"86,883,370"`` / ``86883370`` / ``""`` into ``int`` or ``None``."""
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    text = str(value).strip().replace(",", "").replace(" ", "")
    if not text or text in {"-", "None", "null"}:
        return None
    try:
        return int(float(text))
    except ValueError:
        return None


def parse_datetime(value: Any) -> datetime | None:
    """Parse the date/time shapes these APIs use, dropping sentinel values."""
    if value is None or isinstance(value, datetime):
        return value
    text = str(value).strip()
    if not text or text in {"-", "None", "null"}:
        return None
    if text[:4].isdigit() and int(text[:4]) >= SENTINEL_YEAR:
        return None
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def clean_text(value: Any) -> str | None:
    """Trim a string field, mapping empty and placeholder values to ``None``."""
    if value is None:
        return None
    text = str(value).strip()
    if not text or text in {"-", "None", "null"}:
        return None
    return text


def _first_present(row: Mapping[str, Any], *keys: str) -> Any:
    """Return the first non-empty value among ``keys``."""
    for key in keys:
        value = row.get(key)
        if value is None:
            continue
        if isinstance(value, str) and not value.strip():
            continue
        return value
    return None


def _exportable(record: Any) -> dict[str, Any]:
    """Field/value pairs for CSV, JSON, and table output (``raw`` excluded)."""
    result: dict[str, Any] = {}
    for f in dataclasses.fields(record):
        if f.metadata.get("export") is False:
            continue
        value = getattr(record, f.name)
        if isinstance(value, datetime):
            value = value.strftime("%Y-%m-%d %H:%M:%S")
        result[f.name] = value
    return result


@dataclass(slots=True)
class BidNotice:
    """One KONEPS (G2B) bid notice: one notice number plus its revision round."""

    notice_no: str
    notice_ord: str | None = None
    title: str | None = None
    notice_kind: str | None = None
    notice_dt: datetime | None = None
    agency: str | None = None
    agency_code: str | None = None
    demand_agency: str | None = None
    demand_agency_code: str | None = None
    bid_method: str | None = None
    contract_method: str | None = None
    bid_begin_dt: datetime | None = None
    bid_close_dt: datetime | None = None
    open_dt: datetime | None = None
    estimated_price: int | None = None
    budget_amount: int | None = None
    industry: str | None = None
    region_limit: str | None = None
    product_class: str | None = None
    spec_doc_url: str | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False, metadata={"export": False})

    @classmethod
    def from_api(cls, row: Mapping[str, Any]) -> BidNotice:
        spec_url = None
        for index in range(1, 11):
            candidate = clean_text(row.get(f"ntceSpecDocUrl{index}"))
            if candidate:
                spec_url = candidate
                break
        return cls(
            notice_no=clean_text(row.get("bidNtceNo")) or "",
            notice_ord=clean_text(row.get("bidNtceOrd")),
            title=clean_text(row.get("bidNtceNm")),
            notice_kind=clean_text(row.get("ntceKindNm")),
            notice_dt=parse_datetime(row.get("bidNtceDt")),
            agency=clean_text(row.get("ntceInsttNm")),
            agency_code=clean_text(row.get("ntceInsttCd")),
            demand_agency=clean_text(row.get("dminsttNm")),
            demand_agency_code=clean_text(row.get("dminsttCd")),
            bid_method=clean_text(row.get("bidMethdNm")),
            contract_method=clean_text(row.get("cntrctCnclsMthdNm")),
            bid_begin_dt=parse_datetime(row.get("bidBeginDt")),
            bid_close_dt=parse_datetime(row.get("bidClseDt")),
            open_dt=parse_datetime(row.get("opengDt")),
            estimated_price=parse_amount(_first_present(row, "presmptPrce", "asgnBdgtAmt")),
            budget_amount=parse_amount(row.get("bdgtAmt")),
            industry=clean_text(_first_present(row, "indstrytyNm", "indstryClsfcNm")),
            region_limit=clean_text(
                _first_present(row, "prtcptLmtRgnNm", "rgnLmtNm", "jntcontrctDutyRgnNm1")
            ),
            product_class=clean_text(
                _first_present(row, "dtilPrdctClsfcNoNm", "prdctClsfcNoNm", "dtilPrdctClsfcNo")
            ),
            spec_doc_url=spec_url,
            raw=dict(row),
        )

    @property
    def key(self) -> tuple[str, str]:
        """Identity of the record across paginated or windowed queries."""
        return (self.notice_no, self.notice_ord or "000")

    def amount(self) -> int | None:
        """Best available size of the bid: estimated price, else the budget."""
        return self.estimated_price if self.estimated_price is not None else self.budget_amount

    def as_dict(self) -> dict[str, Any]:
        return _exportable(self)


@dataclass(slots=True)
class Award:
    """One KONEPS (G2B) award result: the winning bidder and amount."""

    notice_no: str
    notice_ord: str | None = None
    title: str | None = None
    demand_agency: str | None = None
    winner: str | None = None
    winner_business_no: str | None = None
    bid_amount: int | None = None
    bid_rate: float | None = None
    participants: int | None = None
    opened_at: datetime | None = None
    registered_at: datetime | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False, metadata={"export": False})

    @classmethod
    def from_api(cls, row: Mapping[str, Any]) -> Award:
        rate = row.get("sucsfbidRate")
        try:
            bid_rate = float(str(rate).replace(",", "")) if rate not in (None, "") else None
        except ValueError:
            bid_rate = None
        return cls(
            notice_no=clean_text(row.get("bidNtceNo")) or "",
            notice_ord=clean_text(row.get("bidNtceOrd")),
            title=clean_text(row.get("bidNtceNm")),
            demand_agency=clean_text(row.get("dminsttNm")),
            winner=clean_text(_first_present(row, "bidwinnrNm", "sucsfbidCorpNm")),
            winner_business_no=clean_text(row.get("bidwinnrBizno")),
            bid_amount=parse_amount(_first_present(row, "sucsfbidAmt", "sucsfbidPrce")),
            bid_rate=bid_rate,
            participants=parse_amount(row.get("prtcptCnum")),
            opened_at=parse_datetime(_first_present(row, "rlOpengDt", "opengDt")),
            registered_at=parse_datetime(_first_present(row, "rgstDt", "inptDt")),
            raw=dict(row),
        )

    @property
    def key(self) -> tuple[str, str]:
        return (self.notice_no, self.notice_ord or "000")

    def amount(self) -> int | None:
        return self.bid_amount

    def as_dict(self) -> dict[str, Any]:
        return _exportable(self)


ONBID_DETAIL_URL = (
    "https://www.onbid.co.kr/op/cltrpbancinf/cltrdtl/CltrDtlController/mvmnCltrDtl.do"
)


@dataclass(slots=True)
class OnbidItem:
    """One Onbid public-auction item (real estate or movable property)."""

    item_no: str
    condition_no: str | None = None
    name: str | None = None
    property_type: str | None = None
    status: str | None = None
    status_code: str | None = None
    disposal_method: str | None = None
    usage_major: str | None = None
    usage_middle: str | None = None
    usage_sub: str | None = None
    address_sido: str | None = None
    address_sgg: str | None = None
    address_emd: str | None = None
    appraisal_amount: int | None = None
    min_bid_price: int | None = None
    failed_count: int | None = None
    round_no: int | None = None
    bid_start_dt: datetime | None = None
    bid_end_dt: datetime | None = None
    private_contract_yn: str | None = None
    pnu: str | None = None
    detail_url: str | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False, metadata={"export": False})

    @classmethod
    def from_api(cls, row: Mapping[str, Any]) -> OnbidItem:
        kwargs = {
            "onbidCltrno": row.get("onbidCltrno"),
            "onbidPbancNo": row.get("onbidPbancNo"),
            "pbctNo": row.get("pbctNo"),
            "pbctCdtnNo": row.get("pbctCdtnNo"),
        }
        # The detail page answers HTTP 500 when any of its four identifiers is
        # missing, so a link is only produced when all four are present.
        detail_url = None
        if all(clean_text(value) for value in kwargs.values()):
            query = "&".join(f"{key}={clean_text(value)}" for key, value in kwargs.items())
            detail_url = f"{ONBID_DETAIL_URL}?{query}"
        return cls(
            item_no=clean_text(row.get("cltrMngNo")) or "",
            condition_no=clean_text(row.get("pbctCdtnNo")),
            name=clean_text(row.get("onbidCltrNm")),
            property_type=clean_text(row.get("prptDivNm")),
            status=clean_text(row.get("pbctStatNm")),
            status_code=clean_text(row.get("pbctStatCd")),
            disposal_method=clean_text(row.get("dspsMthodNm")),
            usage_major=clean_text(row.get("cltrUsgLclsCtgrNm")),
            usage_middle=clean_text(row.get("cltrUsgMclsCtgrNm")),
            usage_sub=clean_text(row.get("cltrUsgSclsCtgrNm")),
            address_sido=clean_text(row.get("lctnSdnm")),
            address_sgg=clean_text(row.get("lctnSggnm")),
            address_emd=clean_text(row.get("lctnEmdNm")),
            appraisal_amount=parse_amount(row.get("apslEvlAmt")),
            min_bid_price=parse_amount(row.get("lowstBidPrcIndctCont")),
            failed_count=parse_amount(row.get("usbdNft")),
            round_no=parse_amount(row.get("pbctNsq")),
            bid_start_dt=parse_datetime(row.get("cltrBidBgngDt")),
            bid_end_dt=parse_datetime(row.get("cltrBidEndDt")),
            private_contract_yn=clean_text(row.get("pvctTrgtYn")),
            pnu=clean_text(_first_present(row, "ltnoPnu", "rdnmPnu")),
            detail_url=detail_url,
            raw=dict(row),
        )

    @property
    def key(self) -> tuple[str, str]:
        return (self.item_no, self.condition_no or "")

    def amount(self) -> int | None:
        return self.min_bid_price if self.min_bid_price is not None else self.appraisal_amount

    def discount_rate(self) -> float | None:
        """Lowest bid price as a share of the appraised value (can exceed 1.0)."""
        if not self.appraisal_amount or self.min_bid_price is None:
            return None
        return self.min_bid_price / self.appraisal_amount

    def as_dict(self) -> dict[str, Any]:
        return _exportable(self)
