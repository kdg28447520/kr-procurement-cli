"""Writing records out: a console table, CSV, JSON, or newline-delimited JSON.

The table renderer counts East Asian wide characters (Hangul, Han, Kana) as two
columns so Korean titles stay aligned in a monospace terminal.
"""

from __future__ import annotations

import csv
import io
import json
import sys
import unicodedata
from collections.abc import Sequence
from pathlib import Path
from typing import Any, TextIO

__all__ = [
    "FORMATS",
    "display_width",
    "render_table",
    "records_to_rows",
    "write_records",
]

FORMATS = ("table", "csv", "json", "ndjson")


def display_width(text: str) -> int:
    """Terminal width of ``text``, counting wide characters as two columns."""
    return sum(2 if unicodedata.east_asian_width(ch) in {"W", "F"} else 1 for ch in text)


def _truncate(text: str, width: int) -> str:
    if display_width(text) <= width:
        return text
    out: list[str] = []
    used = 0
    for ch in text:
        char_width = 2 if unicodedata.east_asian_width(ch) in {"W", "F"} else 1
        if used + char_width > width - 1:
            break
        out.append(ch)
        used += char_width
    return "".join(out) + "…"


def _pad(text: str, width: int, *, align: str = "left") -> str:
    gap = max(0, width - display_width(text))
    return " " * gap + text if align == "right" else text + " " * gap


def _cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        return f"{value:g}"
    return str(value)


def records_to_rows(records: Sequence[Any]) -> list[dict[str, Any]]:
    """Convert records into plain dictionaries (``raw`` is left out)."""
    return [record.as_dict() for record in records]


def render_table(
    rows: Sequence[dict[str, Any]],
    *,
    columns: Sequence[str] | None = None,
    max_column_width: int = 40,
) -> str:
    """Render rows as an aligned text table, dropping columns that are all empty."""
    if not rows:
        return "(no records)"
    fieldnames = list(columns) if columns else list(rows[0].keys())
    visible = [name for name in fieldnames if any(_cell(row.get(name)) for row in rows)]
    if not visible:
        return "(no records)"

    numeric = {}
    for name in visible:
        values = [_cell(row.get(name)) for row in rows if _cell(row.get(name))]
        numeric[name] = bool(values) and all(_is_number(value) for value in values)

    widths = {}
    for name in visible:
        cells = [_truncate(_cell(row.get(name)), max_column_width) for row in rows]
        header = _truncate(name, max_column_width)
        widths[name] = max([display_width(header)] + [display_width(cell) for cell in cells])

    lines = [
        "  ".join(_pad(_truncate(name, max_column_width), widths[name]) for name in visible),
        "  ".join("-" * widths[name] for name in visible),
    ]
    for row in rows:
        lines.append(
            "  ".join(
                _pad(
                    _truncate(_cell(row.get(name)), max_column_width),
                    widths[name],
                    align="right" if numeric[name] else "left",
                )
                for name in visible
            ).rstrip()
        )
    return "\n".join(lines)


def _is_number(text: str) -> bool:
    try:
        float(text.replace(",", ""))
    except ValueError:
        return False
    return True


def write_records(
    records: Sequence[Any],
    *,
    fmt: str = "table",
    out: str | Path | None = None,
    stream: TextIO | None = None,
    columns: Sequence[str] | None = None,
    max_column_width: int = 40,
) -> int:
    """Write records in ``fmt`` and return how many were written.

    ``out`` writes to a file; otherwise the text goes to ``stream`` (stdout by
    default).  CSV and NDJSON stream naturally, JSON is indented for reading.
    """
    fmt = fmt.lower()
    if fmt not in FORMATS:
        raise ValueError(f"Unknown format {fmt!r}. Choose one of: {', '.join(FORMATS)}.")

    rows = records_to_rows(records)
    if columns:
        rows = [{name: row.get(name) for name in columns} for row in rows]

    buffer = io.StringIO()
    if fmt == "table":
        buffer.write(render_table(rows, max_column_width=max_column_width))
        buffer.write("\n")
    elif fmt == "csv":
        writer = csv.DictWriter(buffer, fieldnames=list(rows[0].keys()) if rows else [])
        if rows:
            writer.writeheader()
            writer.writerows(rows)
    elif fmt == "json":
        json.dump(rows, buffer, ensure_ascii=False, indent=2)
        buffer.write("\n")
    else:  # ndjson
        for row in rows:
            buffer.write(json.dumps(row, ensure_ascii=False))
            buffer.write("\n")

    text = buffer.getvalue()
    if out is not None:
        path = Path(out)
        if path.parent and str(path.parent) not in {"", "."}:
            path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    else:
        (stream or sys.stdout).write(text)
    return len(rows)
