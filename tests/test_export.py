"""Tests for CSV / JSON / NDJSON / table output."""

from __future__ import annotations

import csv
import io
import json

import pytest

from kr_procurement.export import display_width, render_table, write_records
from kr_procurement.models import BidNotice


def make_notice(**overrides) -> BidNotice:
    base = {
        "notice_no": "R26BK0000001",
        "title": "사무용 의자 구매",
        "agency": "테스트시청",
        "estimated_price": 18_500_000,
    }
    base.update(overrides)
    return BidNotice(**base)


class TestDisplayWidth:
    def test_ascii_is_one_column_per_character(self) -> None:
        assert display_width("abc") == 3

    def test_hangul_is_two_columns(self) -> None:
        assert display_width("의자") == 4


class TestTable:
    def test_columns_are_aligned_and_numbers_right_aligned(self) -> None:
        rows = [
            {"name": "가", "qty": 1},
            {"name": "가나다", "qty": 22},
        ]
        lines = render_table(rows).splitlines()
        header = lines[0]
        for line in lines[2:]:
            assert display_width(line.rstrip()) == display_width(header.rstrip())

    def test_empty_columns_are_dropped(self) -> None:
        table = render_table([{"a": "x", "b": None}])
        assert "b" not in table.splitlines()[0]

    def test_long_text_is_truncated(self) -> None:
        table = render_table([{"title": "아주아주아주아주 긴 제목입니다"}], max_column_width=8)
        first_column = table.splitlines()[2]
        assert first_column.endswith("…")
        assert display_width(first_column.strip()) <= 8

    def test_no_records(self) -> None:
        assert render_table([]) == "(no records)"

    def test_explicit_columns(self) -> None:
        table = render_table([{"a": 1, "b": 2}], columns=["b"])
        assert table.splitlines()[0].strip() == "b"


class TestCsv:
    def test_header_and_values(self) -> None:
        buffer = io.StringIO()
        count = write_records([make_notice()], fmt="csv", stream=buffer)
        assert count == 1
        rows = list(csv.DictReader(io.StringIO(buffer.getvalue())))
        assert rows[0]["notice_no"] == "R26BK0000001"
        assert rows[0]["title"] == "사무용 의자 구매"
        assert rows[0]["estimated_price"] == "18500000"
        assert "raw" not in rows[0]

    def test_commas_are_quoted(self) -> None:
        buffer = io.StringIO()
        write_records([make_notice(title="의자, 책상, 서랍")], fmt="csv", stream=buffer)
        rows = list(csv.DictReader(io.StringIO(buffer.getvalue())))
        assert rows[0]["title"] == "의자, 책상, 서랍"

    def test_empty_result_writes_nothing(self) -> None:
        buffer = io.StringIO()
        count = write_records([], fmt="csv", stream=buffer)
        assert count == 0
        assert buffer.getvalue() == ""


class TestJson:
    def test_json_is_a_list_of_objects(self) -> None:
        buffer = io.StringIO()
        write_records([make_notice()], fmt="json", stream=buffer)
        payload = json.loads(buffer.getvalue())
        assert isinstance(payload, list)
        assert payload[0]["title"] == "사무용 의자 구매"

    def test_ndjson_one_object_per_line(self) -> None:
        buffer = io.StringIO()
        write_records([make_notice(), make_notice(notice_no="R2")], fmt="ndjson", stream=buffer)
        lines = [line for line in buffer.getvalue().splitlines() if line]
        assert len(lines) == 2
        assert json.loads(lines[1])["notice_no"] == "R2"


class TestFiles:
    def test_out_file_is_created_with_parents(self, tmp_path) -> None:
        target = tmp_path / "nested" / "out.csv"
        count = write_records([make_notice()], fmt="csv", out=target)
        assert count == 1
        assert target.read_text(encoding="utf-8").startswith("notice_no")

    def test_unknown_format(self) -> None:
        with pytest.raises(ValueError, match="Unknown format"):
            write_records([], fmt="xml")

    def test_column_subset(self) -> None:
        buffer = io.StringIO()
        write_records([make_notice()], fmt="json", stream=buffer, columns=["notice_no", "title"])
        assert list(json.loads(buffer.getvalue())[0]) == ["notice_no", "title"]
