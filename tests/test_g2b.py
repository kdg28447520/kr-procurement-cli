"""Tests for the KONEPS (G2B) clients and date-window handling."""

from __future__ import annotations

from datetime import datetime, timedelta

import httpx
import pytest

from helpers import AWARD_ROW, BID_ROW, Recorder, envelope
from kr_procurement.client import ApiClient
from kr_procurement.errors import ApiError
from kr_procurement.g2b import G2BAwardClient, G2BBidNoticeClient, iter_date_windows, resolve_window

NOW = datetime(2026, 12, 19, 8, 30)


def make_client(*responses: dict) -> tuple[ApiClient, Recorder]:
    recorder = Recorder(*responses)
    return ApiClient(api_key="test-key", transport=httpx.MockTransport(recorder)), recorder


class TestDateWindows:
    def test_short_range_is_one_window(self) -> None:
        windows = list(iter_date_windows(datetime(2026, 1, 1), datetime(2026, 1, 7, 23, 59)))
        assert windows == [(datetime(2026, 1, 1), datetime(2026, 1, 7, 23, 59))]

    def test_long_range_is_split_without_gaps_or_overlap(self) -> None:
        start, end = datetime(2026, 1, 1), datetime(2026, 1, 20, 23, 59)
        windows = list(iter_date_windows(start, end))
        assert [(a.day, b.day) for a, b in windows] == [(1, 7), (8, 14), (15, 20)]
        assert windows[0][0] == start
        assert windows[-1][1] == end
        for (_, previous_end), (next_start, _) in zip(windows, windows[1:], strict=False):
            assert next_start - previous_end == timedelta(minutes=1)

    def test_window_length_never_exceeds_seven_days(self) -> None:
        start = datetime(2026, 1, 1)
        end = datetime(2026, 3, 1)
        for window_start, window_end in iter_date_windows(start, end):
            assert (window_end - window_start).days <= 7

    def test_invalid_max_days(self) -> None:
        with pytest.raises(ValueError):
            list(iter_date_windows(datetime(2026, 1, 1), datetime(2026, 1, 2), max_days=0))


class TestResolveWindow:
    def test_defaults_to_last_days(self) -> None:
        start, end = resolve_window(days=3, now=NOW)
        assert end == NOW
        assert (end - start).days == 3

    def test_date_only_end_covers_whole_day(self) -> None:
        start, end = resolve_window("2026-12-17", "2026-12-18")
        assert start == datetime(2026, 12, 17, 0, 0)
        assert end == datetime(2026, 12, 18, 23, 59)

    def test_compact_dates(self) -> None:
        start, end = resolve_window("20261217", "20261218")
        assert start == datetime(2026, 12, 17, 0, 0)
        assert end.hour == 23

    def test_start_after_end(self) -> None:
        with pytest.raises(ValueError):
            resolve_window("2026-12-18", "2026-12-17")

    def test_bad_format(self) -> None:
        with pytest.raises(ValueError, match="Unrecognised date"):
            resolve_window("18/12/2026")


class TestBidNotices:
    def test_list_request_and_mapping(self) -> None:
        client, recorder = make_client(envelope([BID_ROW]))
        notices = list(G2BBidNoticeClient(client).iter_notices(days=7, now=NOW))
        assert len(notices) == 1
        notice = notices[0]
        assert notice.notice_no == "R26BK0000001"
        assert notice.title == "사무용 의자 구매"
        assert notice.demand_agency == "테스트시청 재무과"
        assert notice.estimated_price == 18_500_000
        assert notice.budget_amount == 20_000_000
        assert notice.amount() == 18_500_000
        assert notice.bid_close_dt == datetime(2026, 12, 24, 10, 0)
        assert notice.spec_doc_url == "https://www.g2b.go.kr/example/1"
        assert notice.raw["bidNtceNo"] == "R26BK0000001"

        request = recorder.requests[0]
        assert request.url.path.endswith("/ad/BidPublicInfoService/getBidPblancListInfoThng")
        params = request.url.params
        assert params["inqryDiv"] == "1"
        assert params["type"] == "json"
        assert params["inqryBgnDt"] == "202612120830"
        assert params["inqryEndDt"] == "202612190829"
        client.close()

    def test_long_range_makes_several_requests(self) -> None:
        client, recorder = make_client(envelope([BID_ROW]))
        notices = list(G2BBidNoticeClient(client).iter_notices(days=15, now=NOW))
        assert len(recorder.requests) == 3
        assert len(notices) == 1  # the same notice came back three times
        client.close()

    def test_duplicate_rows_are_dropped(self) -> None:
        client, _ = make_client(envelope([BID_ROW, BID_ROW]))
        notices = list(G2BBidNoticeClient(client).iter_notices(days=3, now=NOW))
        assert len(notices) == 1
        client.close()

    def test_keyword_uses_the_search_operation(self) -> None:
        client, recorder = make_client(envelope([BID_ROW]))
        list(G2BBidNoticeClient(client).iter_notices(keyword="의자", days=3, now=NOW))
        request = recorder.requests[0]
        assert request.url.path.endswith("/getBidPblancListInfoThngPPSSrch")
        assert request.url.params["bidNtceNm"] == "의자"
        client.close()

    def test_notice_number_lookup(self) -> None:
        client, recorder = make_client(envelope([BID_ROW]))
        notices = list(G2BBidNoticeClient(client).iter_notices(notice_no="R26BK0000001"))
        assert notices[0].notice_no == "R26BK0000001"
        params = recorder.requests[0].url.params
        assert params["inqryDiv"] == "2"
        assert params["bidNtceNo"] == "R26BK0000001"
        assert "inqryBgnDt" not in params
        client.close()

    def test_max_rows_stops_early(self) -> None:
        rows = [dict(BID_ROW, bidNtceNo=f"R26BK000000{i}") for i in range(1, 4)]
        client, _ = make_client(envelope(rows[:2], total=3))
        notices = list(G2BBidNoticeClient(client).iter_notices(days=3, now=NOW, max_rows=1))
        assert len(notices) == 1
        client.close()

    def test_unknown_category(self) -> None:
        client, _ = make_client(envelope([]))
        with pytest.raises(ValueError, match="Unknown category"):
            list(G2BBidNoticeClient(client).iter_notices(category="foods"))
        client.close()

    def test_api_error_propagates(self) -> None:
        client, _ = make_client(
            envelope([], code="30", message="SERVICE_KEY_IS_NOT_REGISTERED_ERROR")
        )
        with pytest.raises(ApiError):
            list(G2BBidNoticeClient(client).iter_notices(days=1, now=NOW))
        client.close()


class TestAwards:
    def test_mapping(self) -> None:
        client, recorder = make_client(envelope([AWARD_ROW]))
        awards = list(G2BAwardClient(client).iter_awards(days=7, now=NOW))
        award = awards[0]
        assert award.winner == "예시가구 주식회사"
        assert award.bid_amount == 16_280_000
        assert award.bid_rate == 88.0
        assert award.participants == 7
        assert award.opened_at == datetime(2026, 12, 24, 11, 0)
        assert recorder.requests[0].url.path.endswith(
            "/as/ScsbidInfoService/getScsbidListSttusThng"
        )
        client.close()

    def test_demand_agency_uses_search_operation(self) -> None:
        client, recorder = make_client(envelope([AWARD_ROW]))
        list(G2BAwardClient(client).iter_awards(demand_agency="테스트시청", days=2, now=NOW))
        request = recorder.requests[0]
        assert request.url.path.endswith("/getScsbidListSttusThngPPSSrch")
        assert request.url.params["dminsttNm"] == "테스트시청"
        client.close()
