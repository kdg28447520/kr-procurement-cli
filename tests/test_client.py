"""Tests for the HTTP client: key handling, envelopes, retries, pagination."""

from __future__ import annotations

import httpx
import pytest

from helpers import BID_ROW, Recorder, envelope
from kr_procurement.client import ApiClient, normalise_api_key, parse_page
from kr_procurement.errors import ApiError, ConfigError, TransportError


class TestApiKey:
    def test_missing_key_raises_config_error(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("DATA_GO_KR_API_KEY", raising=False)
        with pytest.raises(ConfigError, match="DATA_GO_KR_API_KEY"):
            ApiClient()

    def test_env_key_is_used(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("DATA_GO_KR_API_KEY", "abc from env")
        client = ApiClient(transport=httpx.MockTransport(Recorder(envelope([]))))
        assert client.has_api_key is True
        client.close()

    def test_encoded_key_is_decoded_once(self) -> None:
        # The portal hands out an "Encoding" key that is already percent-encoded.
        assert normalise_api_key("a%2Bb%2Fc%3D%3D") == "a+b/c=="

    def test_key_is_not_in_repr(self) -> None:
        client = ApiClient(api_key="super-secret-key", transport=httpx.MockTransport(Recorder()))
        assert "super-secret-key" not in repr(client)
        client.close()


class TestParsePage:
    def test_list_items(self) -> None:
        page = parse_page(envelope([BID_ROW]))
        assert page.total_count == 1
        assert page.items[0]["bidNtceNo"] == "R26BK0000001"

    def test_single_item_object(self) -> None:
        page = parse_page(envelope(BID_ROW))
        assert len(page.items) == 1

    def test_no_data_code_is_an_empty_page(self) -> None:
        page = parse_page(envelope([], code="03", message="NODATA_ERROR"))
        assert page.is_empty

    def test_service_level_error(self) -> None:
        payload = envelope([], code="30", message="SERVICE_KEY_IS_NOT_REGISTERED_ERROR")
        with pytest.raises(ApiError) as excinfo:
            parse_page(payload)
        assert excinfo.value.code == "30"
        assert "SERVICE_KEY_IS_NOT_REGISTERED_ERROR" in str(excinfo.value)

    def test_gateway_level_error(self) -> None:
        payload = {
            "OpenAPI_ServiceResponse": {
                "cmmMsgHeader": {
                    "errMsg": "NO_OPENAPI_SERVICE_ERROR",
                    "returnAuthMsg": "해당 오픈API 서비스가 없거나 폐기됨",
                    "returnReasonCode": "12",
                }
            }
        }
        with pytest.raises(ApiError) as excinfo:
            parse_page(payload)
        assert excinfo.value.code == "12"
        assert "폐기" in str(excinfo.value)

    def test_unexpected_body(self) -> None:
        with pytest.raises(ApiError):
            parse_page(["not", "a", "mapping"])


class TestRequests:
    def test_query_parameters(self, recorded_client: ApiClient, recorder: Recorder) -> None:
        recorded_client.get_page(
            "https://apis.data.go.kr/1230000",
            "ad/BidPublicInfoService/getBidPblancListInfoThng",
            {"inqryDiv": "1", "inqryBgnDt": "202601010000", "inqryEndDt": "202601072359"},
            page_no=2,
            num_of_rows=50,
            format_params={"type": "json"},
        )
        request = recorder.requests[0]
        assert request.url.path.endswith("/getBidPblancListInfoThng")
        params = request.url.params
        assert params["serviceKey"] == "test-key"
        assert params["pageNo"] == "2"
        assert params["numOfRows"] == "50"
        assert params["type"] == "json"


class TestRetries:
    def test_retries_on_connection_error_then_succeeds(self) -> None:
        calls = {"count": 0}

        def handler(request: httpx.Request) -> httpx.Response:
            calls["count"] += 1
            if calls["count"] == 1:
                raise httpx.ConnectError("connection reset", request=request)
            return httpx.Response(200, json=envelope([BID_ROW]), request=request)

        client = ApiClient(
            api_key="test-key",
            transport=httpx.MockTransport(handler),
            max_retries=1,
            retry_backoff=0.0,
        )
        page = client.get_page("https://apis.data.go.kr/1230000", "op", {})
        assert len(page.items) == 1
        assert calls["count"] == 2
        client.close()

    def test_gives_up_after_retries(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(503, text="busy", request=request)

        client = ApiClient(
            api_key="test-key",
            transport=httpx.MockTransport(handler),
            max_retries=2,
            retry_backoff=0.0,
        )
        with pytest.raises(TransportError):
            client.get_page("https://apis.data.go.kr/1230000", "op", {})
        client.close()

    def test_non_retryable_status_raises_immediately(self) -> None:
        calls = {"count": 0}

        def handler(request: httpx.Request) -> httpx.Response:
            calls["count"] += 1
            return httpx.Response(404, text="gone", request=request)

        client = ApiClient(
            api_key="test-key",
            transport=httpx.MockTransport(handler),
            max_retries=3,
            retry_backoff=0.0,
        )
        with pytest.raises(TransportError) as excinfo:
            client.get_page("https://apis.data.go.kr/1230000", "op", {})
        assert excinfo.value.status_code == 404
        assert calls["count"] == 1
        client.close()

    def test_non_json_body(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, text="<html>maintenance</html>", request=request)

        client = ApiClient(api_key="test-key", transport=httpx.MockTransport(handler))
        with pytest.raises(TransportError, match="non-JSON"):
            client.get_page("https://apis.data.go.kr/1230000", "op", {})
        client.close()


class TestPacing:
    def test_min_interval_sleeps_between_requests(self) -> None:
        sleeps: list[float] = []
        client = ApiClient(
            api_key="test-key",
            transport=httpx.MockTransport(Recorder(envelope([]))),
            min_interval=1.0,
            sleep=sleeps.append,
            clock=lambda: 100.0,
        )
        client.get_page("https://apis.data.go.kr/1230000", "op", {})
        client.get_page("https://apis.data.go.kr/1230000", "op", {})
        assert sleeps == [1.0]
        client.close()


class TestPagination:
    def _handler(self, pages: dict[str, list[dict]], total: int):
        def handler(request: httpx.Request) -> httpx.Response:
            page_no = request.url.params["pageNo"]
            return httpx.Response(
                200,
                json=envelope(pages[page_no], total=total, page=int(page_no)),
                request=request,
            )

        return handler

    def test_walks_until_total_count(self) -> None:
        rows = [dict(BID_ROW, bidNtceNo=f"R26BK000000{i}") for i in range(1, 4)]
        handler = self._handler({"1": rows[:2], "2": rows[2:]}, total=3)
        client = ApiClient(api_key="test-key", transport=httpx.MockTransport(handler))
        collected = client.collect("https://apis.data.go.kr/1230000", "op", {}, num_of_rows=2)
        assert [row["bidNtceNo"] for row in collected] == [
            "R26BK0000001",
            "R26BK0000002",
            "R26BK0000003",
        ]
        client.close()

    def test_max_rows_truncates(self) -> None:
        rows = [dict(BID_ROW, bidNtceNo=f"R26BK000000{i}") for i in range(1, 4)]
        handler = self._handler({"1": rows[:2], "2": rows[2:]}, total=3)
        client = ApiClient(api_key="test-key", transport=httpx.MockTransport(handler))
        collected = client.collect(
            "https://apis.data.go.kr/1230000", "op", {}, num_of_rows=2, max_rows=1
        )
        assert len(collected) == 1
        client.close()

    def test_empty_first_page_stops(self) -> None:
        client = ApiClient(
            api_key="test-key", transport=httpx.MockTransport(Recorder(envelope([])))
        )
        assert client.collect("https://apis.data.go.kr/1230000", "op", {}) == []
        client.close()
