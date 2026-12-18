"""Tests for the Onbid client: required parameters, parsing, detail links."""

from __future__ import annotations

from datetime import datetime

import httpx
import pytest

from helpers import ONBID_ROW, Recorder, envelope
from kr_procurement.client import ApiClient
from kr_procurement.models import OnbidItem
from kr_procurement.onbid import OnbidClient, _compact_date, _property_codes


def make_client(*responses: dict) -> tuple[ApiClient, Recorder]:
    recorder = Recorder(*responses)
    return ApiClient(api_key="test-key", transport=httpx.MockTransport(recorder)), recorder


class TestPropertyCodes:
    def test_names_and_codes_can_be_mixed(self) -> None:
        assert _property_codes(["seized", "0005"]) == "0007,0005"

    def test_default_is_seized_and_general(self) -> None:
        assert _property_codes(None) == "0007,0005"

    def test_duplicates_are_removed(self) -> None:
        assert _property_codes(["seized", "0007"]) == "0007"

    def test_empty_selection_is_rejected(self) -> None:
        with pytest.raises(ValueError):
            _property_codes([])


class TestItemQuery:
    def test_required_parameters_are_sent(self) -> None:
        client, recorder = make_client(envelope([ONBID_ROW]))
        items = list(
            OnbidClient(client).iter_items(
                property_types=["seized", "general"],
                sido="서울특별시",
                max_rows=1,
            )
        )
        assert len(items) == 1
        request = recorder.requests[0]
        assert request.url.path.endswith("/B010003/OnbidRlstListSrvc2/getRlstCltrList2")
        params = request.url.params
        assert params["prptDivCd"] == "0007,0005"
        assert params["pvctTrgtYn"] == "N"
        assert params["resultType"] == "json"
        assert params["dspsMthodCd"] == "0001"
        assert params["lctnSdnm"] == "서울특별시"
        client.close()

    def test_movable_service(self) -> None:
        client, recorder = make_client(envelope([ONBID_ROW]))
        list(OnbidClient(client).iter_items(kind="movable", max_rows=1))
        assert recorder.requests[0].url.path.endswith(
            "/B010003/OnbidMvastListSrvc2/getMvastCltrList2"
        )
        client.close()

    def test_private_contract_flag(self) -> None:
        client, recorder = make_client(envelope([]))
        list(OnbidClient(client).iter_items(private_contract="y", max_rows=1))
        assert recorder.requests[0].url.params["pvctTrgtYn"] == "Y"
        client.close()

    def test_private_contract_must_be_y_or_n(self) -> None:
        client, _ = make_client(envelope([]))
        with pytest.raises(ValueError, match="private_contract"):
            list(OnbidClient(client).iter_items(private_contract="maybe"))
        client.close()

    def test_unknown_kind(self) -> None:
        client, _ = make_client(envelope([]))
        with pytest.raises(ValueError, match="Unknown kind"):
            list(OnbidClient(client).iter_items(kind="boat"))
        client.close()

    def test_price_range_and_dates(self) -> None:
        client, recorder = make_client(envelope([]))
        list(
            OnbidClient(client).iter_items(
                min_price=100_000_000,
                max_price=2_000_000_000,
                bid_start="2026-01-02",
                bid_end="2026-01-08",
            )
        )
        params = recorder.requests[0].url.params
        assert params["lowstBidPrcStart"] == "100000000"
        assert params["lowstBidPrcEnd"] == "2000000000"
        assert params["bidPrdYmdStart"] == "20260102"
        assert params["bidPrdYmdEnd"] == "20260108"
        client.close()


class TestItemMapping:
    def test_fields_are_parsed(self) -> None:
        item = OnbidItem.from_api(ONBID_ROW)
        assert item.item_no == "2026-0100-000001"
        assert item.condition_no == "4685522"
        assert item.property_type == "압류재산"
        assert item.status == "입찰진행중"
        assert item.appraisal_amount == 1_510_000_000
        assert item.min_bid_price == 953_089_200
        assert item.failed_count == 2
        assert item.round_no == 3
        assert item.bid_start_dt == datetime(2026, 1, 2, 10, 0)
        assert item.bid_end_dt == datetime(2026, 1, 8, 16, 0)
        assert item.pnu == "1168010100101230001"
        assert item.address_sido == "서울특별시"

    def test_detail_url_contains_every_identifier(self) -> None:
        item = OnbidItem.from_api(ONBID_ROW)
        assert item.detail_url is not None
        for fragment in (
            "onbidCltrno=1746406",
            "onbidPbancNo=754512",
            "pbctNo=9783113",
            "pbctCdtnNo=4685522",
        ):
            assert fragment in item.detail_url

    def test_detail_url_omitted_when_an_identifier_is_missing(self) -> None:
        row = dict(ONBID_ROW)
        row["pbctNo"] = ""
        assert OnbidItem.from_api(row).detail_url is None

    def test_sentinel_dates_are_dropped(self) -> None:
        row = dict(ONBID_ROW, cltrBidBgngDt="299901021000")
        item = OnbidItem.from_api(row)
        assert item.bid_start_dt is None
        assert item.raw["cltrBidBgngDt"] == "299901021000"

    def test_discount_rate(self) -> None:
        item = OnbidItem.from_api(ONBID_ROW)
        assert item.discount_rate() == pytest.approx(953_089_200 / 1_510_000_000)

    def test_discount_rate_needs_an_appraisal(self) -> None:
        row = dict(ONBID_ROW, apslEvlAmt="")
        assert OnbidItem.from_api(row).discount_rate() is None

    def test_as_dict_hides_raw(self) -> None:
        assert "raw" not in OnbidItem.from_api(ONBID_ROW).as_dict()


class TestCompactDate:
    def test_iso_and_compact(self) -> None:
        assert _compact_date("2026-01-02") == "20260102"
        assert _compact_date("20260102") == "20260102"
        assert _compact_date(datetime(2026, 1, 2, 10, 0)) == "20260102"

    def test_rejects_nonsense(self) -> None:
        with pytest.raises(ValueError):
            _compact_date("next tuesday")
