"""Tests for the command line interface."""

from __future__ import annotations

import json
import os

import httpx
import pytest

from helpers import AWARD_ROW, BID_ROW, ONBID_ROW, Recorder, envelope
from kr_procurement.cli import load_env_file, main
from kr_procurement.client import ApiClient
from kr_procurement.errors import ConfigError


def mock_client(*responses) -> tuple[ApiClient, Recorder]:
    recorder = Recorder(*responses)
    return ApiClient(api_key="test-key", transport=httpx.MockTransport(recorder)), recorder


class TestParser:
    def test_version(self, capsys: pytest.CaptureFixture[str]) -> None:
        with pytest.raises(SystemExit) as excinfo:
            main(["--version"])
        assert excinfo.value.code == 0
        assert "0.1.0" in capsys.readouterr().out

    def test_help_lists_subcommands(self, capsys: pytest.CaptureFixture[str]) -> None:
        with pytest.raises(SystemExit):
            main(["--help"])
        out = capsys.readouterr().out
        assert "g2b" in out and "onbid" in out

    def test_missing_command_exits_with_usage_error(self) -> None:
        with pytest.raises(SystemExit) as excinfo:
            main([])
        assert excinfo.value.code == 2


class TestMissingKey:
    def test_reports_config_error(self, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
        monkeypatch.delenv("DATA_GO_KR_API_KEY", raising=False)
        assert main(["g2b", "bids"]) == 2
        err = capsys.readouterr().err
        assert "DATA_GO_KR_API_KEY" in err
        assert "hint" in err


class TestEnvFile:
    def test_values_are_loaded(self, tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("DATA_GO_KR_API_KEY", raising=False)
        path = tmp_path / ".env"
        path.write_text("# comment\nDATA_GO_KR_API_KEY=from-file\n\nOTHER=x\n", encoding="utf-8")
        load_env_file(path)
        assert os.environ["DATA_GO_KR_API_KEY"] == "from-file"

    def test_existing_environment_wins(self, tmp_path, monkeypatch) -> None:
        monkeypatch.setenv("DATA_GO_KR_API_KEY", "already-set")
        path = tmp_path / ".env"
        path.write_text("DATA_GO_KR_API_KEY=from-file\n", encoding="utf-8")
        load_env_file(path)
        assert os.environ["DATA_GO_KR_API_KEY"] == "already-set"

    def test_missing_file(self, tmp_path) -> None:
        with pytest.raises(ConfigError):
            load_env_file(tmp_path / "nope.env")


class TestBids:
    def test_csv_to_file(self, tmp_path, capsys: pytest.CaptureFixture[str]) -> None:
        client, _ = mock_client(envelope([BID_ROW]))
        target = tmp_path / "bids.csv"
        code = main(
            ["g2b", "bids", "--days", "3", "--format", "csv", "--out", str(target)],
            api_client=client,
        )
        assert code == 0
        content = target.read_text(encoding="utf-8")
        assert "R26BK0000001" in content
        assert "record(s) written to" in capsys.readouterr().err

    def test_table_goes_to_stdout(self, capsys: pytest.CaptureFixture[str]) -> None:
        client, _ = mock_client(envelope([BID_ROW]))
        assert main(["g2b", "bids", "--days", "1"], api_client=client) == 0
        out = capsys.readouterr().out
        assert "사무용 의자 구매" in out

    def test_keyword_filter_and_limit(self, capsys: pytest.CaptureFixture[str]) -> None:
        rows = [BID_ROW, dict(BID_ROW, bidNtceNo="R2", bidNtceNm="책상 구매")]
        client, recorder = mock_client(envelope(rows))
        code = main(
            ["g2b", "bids", "--days", "1", "--keyword", "책상", "--limit", "1", "--format", "json"],
            api_client=client,
        )
        assert code == 0
        payload = json.loads(capsys.readouterr().out)
        assert len(payload) == 1
        assert payload[0]["notice_no"] == "R2"
        assert not recorder.requests[0].url.params.get("bidNtceNm")  # filtering was local

    def test_search_agency_is_sent_to_the_api(self) -> None:
        client, recorder = mock_client(envelope([]))
        main(["g2b", "bids", "--days", "1", "--search-agency", "테스트시청"], api_client=client)
        assert recorder.requests[0].url.params["ntceInsttNm"] == "테스트시청"

    def test_api_error_exit_code(self, capsys: pytest.CaptureFixture[str]) -> None:
        client, _ = mock_client(
            envelope([], code="30", message="SERVICE_KEY_IS_NOT_REGISTERED_ERROR")
        )
        assert main(["g2b", "bids", "--days", "1"], api_client=client) == 1
        assert "SERVICE_KEY" in capsys.readouterr().err


class TestAwards:
    def test_ndjson(self, capsys: pytest.CaptureFixture[str]) -> None:
        client, recorder = mock_client(envelope([AWARD_ROW]))
        code = main(["g2b", "awards", "--days", "2", "--format", "ndjson"], api_client=client)
        assert code == 0
        line = capsys.readouterr().out.strip()
        assert json.loads(line)["winner"] == "예시가구 주식회사"
        assert "ScsbidInfoService" in str(recorder.requests[0].url)

    def test_category_choice(self) -> None:
        client, recorder = mock_client(envelope([AWARD_ROW]))
        main(["g2b", "awards", "--category", "service", "--days", "1"], api_client=client)
        assert recorder.requests[0].url.path.endswith("getScsbidListSttusServc")


class TestOnbid:
    def test_items_json(self, tmp_path, capsys: pytest.CaptureFixture[str]) -> None:
        client, recorder = mock_client(envelope([ONBID_ROW]))
        target = tmp_path / "items.json"
        code = main(
            [
                "onbid",
                "items",
                "--property-type",
                "seized,general",
                "--sido",
                "서울특별시",
                "--format",
                "json",
                "--out",
                str(target),
            ],
            api_client=client,
        )
        assert code == 0
        payload = json.loads(target.read_text(encoding="utf-8"))
        assert payload[0]["item_no"] == "2026-0100-000001"
        params = recorder.requests[0].url.params
        assert params["prptDivCd"] == "0007,0005"
        assert params["resultType"] == "json"

    def test_columns_option(self, capsys: pytest.CaptureFixture[str]) -> None:
        client, _ = mock_client(envelope([ONBID_ROW]))
        main(
            ["onbid", "items", "--format", "json", "--columns", "item_no,min_bid_price"],
            api_client=client,
        )
        payload = json.loads(capsys.readouterr().out)
        assert list(payload[0]) == ["item_no", "min_bid_price"]

    def test_invalid_private_contract_is_a_usage_error(self, capsys) -> None:
        client, _ = mock_client(envelope([]))
        with pytest.raises(SystemExit):
            main(["onbid", "items", "--private-contract", "maybe"], api_client=client)
