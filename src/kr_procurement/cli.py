"""Command line interface: ``kr-proc``.

Examples
--------
List goods bid notices closing soon, as a table::

    kr-proc g2b bids --category goods --days 3 --closing-within 24 --open-only

Search a keyword and write CSV::

    kr-proc g2b bids --keyword "office chair" --days 7 --format csv --out chairs.csv

Recent award results for services::

    kr-proc g2b awards --category service --days 7 --format ndjson

Onbid seized and general real estate in one province::

    kr-proc onbid items --property-type seized,general --sido 서울특별시 --limit 50
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

from .client import API_KEY_ENV, ApiClient
from .errors import ConfigError, KrProcurementError
from .export import FORMATS, write_records
from .filters import RecordFilter
from .g2b import CATEGORY_OPERATIONS, G2BAwardClient, G2BBidNoticeClient
from .onbid import PROPERTY_TYPES, OnbidClient

__all__ = ["build_parser", "load_env_file", "main"]

LOGGER = logging.getLogger("kr_procurement")

EXIT_OK = 0
EXIT_RUNTIME = 1
EXIT_USAGE = 2


def load_env_file(path: str | Path) -> None:
    """Load ``KEY=VALUE`` lines from a .env file without overriding real env vars."""
    env_path = Path(path)
    if not env_path.is_file():
        raise ConfigError(f"Env file not found: {env_path}")
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip("'\"")
        if key:
            os.environ.setdefault(key, value)


def _amount(value: str) -> int:
    try:
        return int(str(value).replace(",", "").replace("_", "").strip())
    except ValueError:
        raise argparse.ArgumentTypeError(f"not an amount: {value!r}") from None


def _positive_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not an integer: {value!r}") from None
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return parsed


def _output_options() -> argparse.ArgumentParser:
    parent = argparse.ArgumentParser(add_help=False)
    group = parent.add_argument_group("output")
    group.add_argument(
        "--format", dest="fmt", choices=FORMATS, default="table", help="output format"
    )
    group.add_argument("--out", help="write to this file instead of stdout")
    group.add_argument("--limit", type=_positive_int, help="stop after this many records")
    group.add_argument("--columns", help="comma-separated columns to keep, e.g. title,agency")
    group.add_argument("--width", type=_positive_int, default=40, help="max table column width")
    return parent


def _filter_options() -> argparse.ArgumentParser:
    parent = argparse.ArgumentParser(add_help=False)
    group = parent.add_argument_group("filters (applied locally)")
    group.add_argument(
        "--keyword", action="append", default=[], help="keep rows matching any keyword"
    )
    group.add_argument(
        "--exclude", action="append", default=[], help="drop rows matching any keyword"
    )
    group.add_argument(
        "--agency", action="append", default=[], help="keep rows from these agencies"
    )
    group.add_argument(
        "--region", action="append", default=[], help="keep rows mentioning this region"
    )
    group.add_argument("--min-amount", type=_amount, help="minimum amount in KRW")
    group.add_argument("--max-amount", type=_amount, help="maximum amount in KRW")
    group.add_argument(
        "--closing-within",
        type=float,
        metavar="HOURS",
        help="keep rows whose bid closes within this many hours from now",
    )
    group.add_argument(
        "--open-only", action="store_true", help="drop rows whose bid already closed"
    )
    return parent


def _period_options() -> argparse.ArgumentParser:
    parent = argparse.ArgumentParser(add_help=False)
    group = parent.add_argument_group(
        "period (required parameters use the publication date; max 7 days per request)"
    )
    group.add_argument("--days", type=_positive_int, default=7, help="default window ending now")
    group.add_argument("--start", help="YYYY-MM-DD or YYYYMMDD")
    group.add_argument("--end", help="YYYY-MM-DD or YYYYMMDD (default: now)")
    return parent


def _connection_options() -> argparse.ArgumentParser:
    parent = argparse.ArgumentParser(add_help=False)
    group = parent.add_argument_group("requests")
    group.add_argument("--rows", type=_positive_int, default=100, help="rows per API request")
    group.add_argument("--timeout", type=float, default=20.0, help="HTTP timeout in seconds")
    group.add_argument("--retries", type=int, default=2, help="retries for transient failures")
    group.add_argument(
        "--pace", type=float, default=0.0, metavar="SECONDS", help="minimum delay between requests"
    )
    return parent


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="kr-proc",
        description=(
            "Query Korean public procurement open data: KONEPS (나라장터) bid notices and "
            "award results, and Onbid (온비드) public auction items."
        ),
        epilog=(
            "A data.go.kr service key is read from the DATA_GO_KR_API_KEY environment "
            "variable only. See README.md for how to issue one."
        ),
    )
    parser.add_argument("--version", action="version", version="%(prog)s 0.1.0")
    parser.add_argument("--env-file", help="load DATA_GO_KR_API_KEY from this .env file")
    parser.add_argument(
        "-v", "--verbose", action="count", default=0, help="log requests (never the key)"
    )

    groups = parser.add_subparsers(dest="group", required=True, metavar="{g2b,onbid}")

    g2b = groups.add_parser("g2b", help="KONEPS (나라장터) data")
    g2b_commands = g2b.add_subparsers(dest="command", required=True, metavar="{bids,awards}")

    bids = g2b_commands.add_parser(
        "bids",
        help="bid notices (입찰공고)",
        parents=[
            _period_options(),
            _filter_options(),
            _connection_options(),
            _output_options(),
        ],
    )
    bids.add_argument("--category", choices=sorted(CATEGORY_OPERATIONS), default="goods")
    bids.add_argument("--notice-no", help="look up a single notice number")
    bids.add_argument("--search-agency", help="공고기관 name, sent to the API")
    bids.add_argument("--demand-agency", help="수요기관 name, sent to the API")
    bids.add_argument("--industry", help="업종명, sent to the API")
    bids.add_argument("--min-price", type=_amount, help="추정가격 lower bound, sent to the API")
    bids.add_argument("--max-price", type=_amount, help="추정가격 upper bound, sent to the API")
    bids.set_defaults(handler=_run_bids)

    awards = g2b_commands.add_parser(
        "awards",
        help="award and opening results (낙찰정보)",
        parents=[_period_options(), _filter_options(), _connection_options(), _output_options()],
    )
    awards.add_argument("--category", choices=sorted(CATEGORY_OPERATIONS), default="goods")
    awards.add_argument("--notice-no", help="look up a single notice number")
    awards.add_argument("--demand-agency", help="수요기관 name, sent to the API")
    awards.set_defaults(handler=_run_awards)

    onbid = groups.add_parser("onbid", help="Onbid (온비드) public auction items")
    onbid_commands = onbid.add_subparsers(dest="command", required=True, metavar="{items}")
    items = onbid_commands.add_parser(
        "items",
        help="auction items open for bidding",
        parents=[_filter_options(), _connection_options(), _output_options()],
    )
    items.add_argument("--kind", choices=["realestate", "movable"], default="realestate")
    items.add_argument(
        "--property-type",
        action="append",
        help=f"repeatable or comma-separated: {', '.join(sorted(PROPERTY_TYPES))}",
    )
    items.add_argument("--private-contract", choices=["N", "Y"], default="N")
    items.add_argument("--disposal", default="0001", help="disposal method code (0001: sale)")
    items.add_argument("--usage-major", help="용도 대분류, e.g. 부동산")
    items.add_argument("--usage-middle", help="용도 중분류, e.g. 주거용건물")
    items.add_argument("--sido", help="시도, e.g. 서울특별시")
    items.add_argument("--sgg", help="시군구, e.g. 강남구")
    items.add_argument("--emd", help="읍면동")
    items.add_argument("--min-price", type=_amount, help="최저입찰가 lower bound")
    items.add_argument("--max-price", type=_amount, help="최저입찰가 upper bound")
    items.add_argument("--bid-start", help="bid period start, YYYY-MM-DD")
    items.add_argument("--bid-end", help="bid period end, YYYY-MM-DD")
    items.set_defaults(handler=_run_items)

    return parser


# -- handlers ---------------------------------------------------------------


def _run_bids(args: argparse.Namespace, api_client: ApiClient) -> Iterable[Any]:
    client = G2BBidNoticeClient(api_client)
    return client.iter_notices(
        category=args.category,
        start=args.start,
        end=args.end,
        days=args.days,
        notice_no=args.notice_no,
        agency=args.search_agency,
        demand_agency=args.demand_agency,
        industry=args.industry,
        min_price=args.min_price,
        max_price=args.max_price,
        num_of_rows=args.rows,
        max_rows=None,
    )


def _run_awards(args: argparse.Namespace, api_client: ApiClient) -> Iterable[Any]:
    client = G2BAwardClient(api_client)
    return client.iter_awards(
        category=args.category,
        start=args.start,
        end=args.end,
        days=args.days,
        notice_no=args.notice_no,
        demand_agency=args.demand_agency,
        num_of_rows=args.rows,
    )


def _run_items(args: argparse.Namespace, api_client: ApiClient) -> Iterable[Any]:
    client = OnbidClient(api_client)
    property_types: list[str] = []
    for value in args.property_type or []:
        property_types.extend(part.strip() for part in value.split(",") if part.strip())
    return client.iter_items(
        kind=args.kind,
        property_types=property_types or None,
        private_contract=args.private_contract,
        disposal_method=args.disposal,
        usage_major=args.usage_major,
        usage_middle=args.usage_middle,
        sido=args.sido,
        sgg=args.sgg,
        emd=args.emd,
        min_price=args.min_price,
        max_price=args.max_price,
        bid_start=args.bid_start,
        bid_end=args.bid_end,
        num_of_rows=min(args.rows, 5000),
    )


def _filter_from_args(args: argparse.Namespace) -> RecordFilter:
    return RecordFilter(
        keywords=tuple(args.keyword or ()),
        exclude_keywords=tuple(args.exclude or ()),
        agencies=tuple(args.agency or ()),
        regions=tuple(args.region or ()),
        min_amount=args.min_amount,
        max_amount=args.max_amount,
        closing_within_hours=args.closing_within,
        include_closed=not getattr(args, "open_only", False),
    )


def _configure_logging(verbose: int) -> None:
    level = logging.WARNING if not verbose else logging.DEBUG
    logging.basicConfig(
        level=level, format="%(levelname)s %(name)s: %(message)s", stream=sys.stderr
    )


def main(argv: Sequence[str] | None = None, *, api_client: ApiClient | None = None) -> int:
    """Run the CLI. Returns a process exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)
    _configure_logging(args.verbose)

    if args.env_file:
        try:
            load_env_file(args.env_file)
        except ConfigError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return EXIT_USAGE

    if api_client is None:
        try:
            api_client = ApiClient(
                timeout=args.timeout, max_retries=args.retries, min_interval=args.pace
            )
        except ConfigError as exc:
            print(f"error: {exc}", file=sys.stderr)
            print(f"hint: export {API_KEY_ENV}=... (see README.md)", file=sys.stderr)
            return EXIT_USAGE

    record_filter = _filter_from_args(args)
    limit = args.limit

    try:
        records: list[Any] = []
        for record in args.handler(args, api_client):
            if record_filter.matches(record):
                records.append(record)
                if limit is not None and len(records) >= limit:
                    break
    except KrProcurementError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_RUNTIME
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE

    columns = [name.strip() for name in (args.columns or "").split(",") if name.strip()] or None
    try:
        written = write_records(
            records,
            fmt=args.fmt,
            out=args.out,
            columns=columns,
            max_column_width=args.width,
        )
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE

    destination = args.out or "stdout"
    print(
        f"{written} record(s) written to {destination} [{args.fmt}; {record_filter.describe()}]",
        file=sys.stderr,
    )
    return EXIT_OK


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
