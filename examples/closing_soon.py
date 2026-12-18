#!/usr/bin/env python3
"""Show goods bid notices that close within the next few hours.

export DATA_GO_KR_API_KEY="..."
python examples/closing_soon.py --hours 24
python examples/closing_soon.py --hours 72 --keyword 의자 --category goods
"""

from __future__ import annotations

import argparse
import sys

from kr_procurement import ApiClient, G2BBidNoticeClient, RecordFilter
from kr_procurement.export import render_table


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hours", type=float, default=24, help="closing horizon in hours")
    parser.add_argument("--days", type=int, default=7, help="how far back to look for notices")
    parser.add_argument("--category", default="goods", help="goods, service, construction, foreign")
    parser.add_argument("--keyword", help="bid notice name keyword")
    parser.add_argument("--limit", type=int, default=200, help="maximum notices to inspect")
    args = parser.parse_args(argv)

    with ApiClient() as client:
        notices = G2BBidNoticeClient(client).iter_notices(
            category=args.category,
            days=args.days,
            keyword=args.keyword,
            max_rows=args.limit,
        )
        closing = list(RecordFilter(closing_within_hours=args.hours).apply(notices))

    if not closing:
        print(f"No notice closes within {args.hours:g} hours.")
        return 0

    closing.sort(key=lambda notice: notice.bid_close_dt or 0)
    print(
        render_table(
            [notice.as_dict() for notice in closing],
            columns=["notice_no", "title", "demand_agency", "estimated_price", "bid_close_dt"],
            max_column_width=40,
        )
    )
    print(f"\n{len(closing)} notice(s) closing within {args.hours:g} hours.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
