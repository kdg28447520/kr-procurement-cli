"""Tests for local record filtering."""

from __future__ import annotations

from datetime import datetime

import pytest

from kr_procurement.filters import RecordFilter, record_amount, record_deadline, record_text
from kr_procurement.models import Award, BidNotice, OnbidItem

NOW = datetime(2026, 12, 19, 9, 0)


def notice(**overrides) -> BidNotice:
    base = {
        "notice_no": "R26BK0000001",
        "title": "사무용 의자 구매",
        "agency": "테스트시청",
        "demand_agency": "테스트시청 재무과",
        "estimated_price": 18_500_000,
        "bid_close_dt": datetime(2026, 12, 19, 15, 0),
    }
    base.update(overrides)
    return BidNotice(**base)


class TestHelpers:
    def test_text_includes_title_and_agencies(self) -> None:
        text = record_text(notice())
        assert "의자" in text
        assert "테스트시청" in text

    def test_amount_prefers_estimated_price(self) -> None:
        assert record_amount(notice()) == 18_500_000

    def test_amount_falls_back_to_budget(self) -> None:
        assert record_amount(notice(estimated_price=None, budget_amount=9_000)) == 9_000

    def test_deadline_prefers_closing_time(self) -> None:
        assert record_deadline(notice()) == datetime(2026, 12, 19, 15, 0)

    def test_award_amount_and_no_deadline(self) -> None:
        award = Award(notice_no="R1", bid_amount=1_000)
        assert record_amount(award) == 1_000
        assert record_deadline(award) is None


class TestKeywordFilter:
    def test_any_keyword_matches(self) -> None:
        filt = RecordFilter(keywords=["의자", "책상"])
        assert filt.matches(notice())
        assert filt.matches(notice(title="책상 구매"))

    def test_no_keyword_match(self) -> None:
        assert not RecordFilter(keywords=["냉장고"]).matches(notice())

    def test_case_insensitive(self) -> None:
        assert RecordFilter(keywords=["OFFICE"]).matches(notice(title="Office Chair"))

    def test_exclude_wins(self) -> None:
        filt = RecordFilter(keywords=["의자"], exclude_keywords=["사무용"])
        assert not filt.matches(notice())

    def test_empty_filter_matches_everything(self) -> None:
        assert RecordFilter().matches(notice())


class TestAgencyAndRegion:
    def test_agency_matches_demand_agency(self) -> None:
        assert RecordFilter(agencies=["재무과"]).matches(notice())

    def test_agency_mismatch(self) -> None:
        assert not RecordFilter(agencies=["다른시청"]).matches(notice())

    def test_region_matches_address(self) -> None:
        item = OnbidItem(
            item_no="2026-0100-000001",
            address_sido="서울특별시",
            address_sgg="강남구",
            min_bid_price=100_000_000,
        )
        assert RecordFilter(regions=["강남구"]).matches(item)
        assert not RecordFilter(regions=["부산"]).matches(item)


class TestAmountFilter:
    def test_inside_range(self) -> None:
        filt = RecordFilter(min_amount=10_000_000, max_amount=20_000_000)
        assert filt.matches(notice())

    def test_outside_range(self) -> None:
        assert not RecordFilter(min_amount=19_000_000).matches(notice())
        assert not RecordFilter(max_amount=18_000_000).matches(notice())

    def test_record_without_amount_is_dropped(self) -> None:
        assert not RecordFilter(min_amount=1).matches(notice(estimated_price=None))

    def test_inverted_range_is_rejected(self) -> None:
        with pytest.raises(ValueError):
            RecordFilter(min_amount=10, max_amount=5)


class TestClosingWindow:
    def test_closes_within_window(self) -> None:
        filt = RecordFilter(closing_within_hours=8, now=NOW)
        assert filt.matches(notice())  # closes at 15:00, six hours from now

    def test_closes_too_late(self) -> None:
        filt = RecordFilter(closing_within_hours=2, now=NOW)
        assert not filt.matches(notice())

    def test_already_closed(self) -> None:
        filt = RecordFilter(closing_within_hours=8, now=datetime(2026, 12, 20, 9, 0))
        assert not filt.matches(notice())

    def test_open_only_keeps_future_bids(self) -> None:
        assert RecordFilter(include_closed=False, now=NOW).matches(notice())
        assert not RecordFilter(include_closed=False, now=datetime(2026, 12, 21)).matches(notice())

    def test_closed_rows_are_kept_by_default(self) -> None:
        assert RecordFilter(now=datetime(2026, 12, 25)).matches(notice())


class TestApplyAndDescribe:
    def test_apply_yields_matching_records(self) -> None:
        records = [notice(), notice(notice_no="R2", title="책상 구매")]
        kept = list(RecordFilter(keywords=["책상"]).apply(records))
        assert [record.notice_no for record in kept] == ["R2"]

    def test_describe(self) -> None:
        text = RecordFilter(keywords=["의자"], min_amount=1_000, closing_within_hours=24).describe()
        assert "keyword=의자" in text
        assert "amount=1000..inf" in text
        assert "closing_within=24h" in text

    def test_describe_when_empty(self) -> None:
        assert RecordFilter().describe() == "no filter"
