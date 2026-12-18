# kr-procurement-cli

[![CI](https://github.com/kdg28447520/kr-procurement-cli/actions/workflows/ci.yml/badge.svg)](https://github.com/kdg28447520/kr-procurement-cli/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%20%7C%203.11%20%7C%203.12%20%7C%203.13-blue)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

A small, typed Python client **and** command line tool for Korea's public
procurement open data:

* **KONEPS / 나라장터 (G2B)** — bid notices and award results published by the Public
  Procurement Service (조달청),
* **Onbid / 온비드** — real-estate and movable-property auction items published by the
  Korea Asset Management Corporation (한국자산관리공사).

Everything comes from official OpenAPI services on the Korean Public Data Portal
([data.go.kr](https://www.data.go.kr/)), is read-only, needs one free service key, and is
normalised into plain Python records you can filter, sort, export, or feed into a
spreadsheet.

```console
$ kr-proc g2b bids --category goods --days 3 --keyword 의자 --format csv --out chairs.csv
12 record(s) written to chairs.csv [csv; keyword=의자]
```

```
notice_no      title                         agency              estimated_price  bid_close_dt
-------------  ----------------------------  ------------------  ---------------  -------------------
R26BK01746231  사무용 의자 및 서랍장 구매    예시시청                   18500000  2026-12-22 10:00:00
R26BK01749007  2026년 동절기 안전표지판 구…  예시도로관리사업소          9900000  2026-12-23 11:00:00
R26BK01750110  복사용지 연간 단가계약        예시교육청                 42000000  2026-12-24 10:00:00
```

## What it covers

| Data | Service on data.go.kr | Operations wrapped |
| --- | --- | --- |
| Bid notices (물품·용역·공사·외자) | [조달청_나라장터 입찰공고정보서비스](https://www.data.go.kr/data/15129394/openapi.do) | `getBidPblancListInfo{Thng,Servc,Cnstwk,Frgcpt}` and their `…PPSSrch` search variants |
| Award results (개찰·낙찰) | [조달청_나라장터 낙찰정보서비스](https://www.data.go.kr/data/15129397/openapi.do) | `getScsbidListSttus{Thng,Servc,Cnstwk,Frgcpt}` and their `…PPSSrch` search variants |
| Auction items — real estate | [한국자산관리공사_온비드 부동산 물건목록 조회서비스](https://www.data.go.kr/data/15157207/openapi.do) | `getRlstCltrList2` |
| Auction items — movable property | [한국자산관리공사_온비드 동산 물건목록 조회서비스](https://www.data.go.kr/data/15157232/openapi.do) | `getMvastCltrList2` |

## Why another wrapper?

The raw APIs are usable but fiddly, and the same five problems show up in every
project that touches them. This package solves each one once:

1. **Every date query is capped at 7 days.** Since 2026-11-10 the portal rejects longer
   ranges on every operation (it used to be one month). Asking for 30 days here simply
   works: the request is split into non-overlapping 7-day windows and the results are
   de-duplicated.
2. **Errors arrive in two different envelopes**, one inside HTTP 200
   (`response.header.resultCode`) and one at the gateway (HTTP 400,
   `OpenAPI_ServiceResponse.cmmMsgHeader`). Both become a single `ApiError`.
3. **The key is issued in two forms** ("Encoding" and "Decoding"). Passing an
   already-encoded key to an HTTP library double-encodes it and the portal returns
   `SERVICE_KEY_IS_NOT_REGISTERED_ERROR`. The key is normalised once, on load.
4. **Numbers and dates are strings.** `"18,500,000"`, `"202609291000"`, and Onbid's
   `"299901021000"` sentinel for "no schedule yet" are all parsed into `int`/`datetime`
   (the sentinel becomes `None`).
5. **Pagination, pacing, and retries** are handled: `totalCount` is followed, transient
   5xx/429 responses are retried with exponential backoff, and an optional minimum
   interval keeps you inside the free-tier quota.

The record types also keep the untouched API row in `.raw`, so nothing is lost when a
schema gains a field.

## Install

Not yet on PyPI; install from source:

```console
git clone https://github.com/kdg28447520/kr-procurement-cli.git
cd kr-procurement-cli
python -m pip install .
# or, for development (adds pytest, ruff, coverage):
python -m pip install -e ".[dev]"
```

Requires Python 3.10+ and [httpx](https://www.python-httpx.org/) (the only runtime
dependency).

## Get an API key

1. Create a free account on [data.go.kr](https://www.data.go.kr/).
2. Apply for the four services in the table above ("활용신청"). Approval is automatic and
   free; the development quota is 1,000 calls per day per service.
3. Copy the service key from *마이페이지 → 인증키 발급*.
4. Export it — the CLI reads **only** this environment variable:

   ```console
   export DATA_GO_KR_API_KEY="your-key"
   # or
   cp .env.example .env      # then edit .env and use --env-file .env
   ```

   Both the "Encoding" and "Decoding" key work.

> The key is never written to disk, logged, or included in `repr()` output.

## Command line

Two entry points are installed: `kr-proc` and `kr-procurement` (identical), plus
`python -m kr_procurement.cli`.

### Bid notices

```console
# What is closing in the next 24 hours (goods)?
kr-proc g2b bids --category goods --days 3 --closing-within 24

# Keyword search, excluding a word, written as JSON
kr-proc g2b bids --keyword 의자 --keyword 책상 --exclude 렌탈 --days 7 --format json --out bids.json

# Construction notices from one agency, over three weeks (split into 7-day windows)
kr-proc g2b bids --category construction --agency "예시시청" --days 21 --limit 50

# One notice by number
kr-proc g2b bids --notice-no R26BK01746231
```

### Award results

```console
# Winner, amount, and award rate for last week's service awards
kr-proc g2b awards --category service --days 7 --format ndjson

# Awards for one notice
kr-proc g2b awards --notice-no R26BK01746231
```

### Onbid auction items

```console
# Seized and general real estate in Seoul, cheapest first (sort in your shell)
kr-proc onbid items --property-type seized,general --sido 서울특별시 --format csv --out seoul.csv

# Movable property (machinery, office equipment, ...) under 10 million KRW
kr-proc onbid items --kind movable --property-type obsolete --max-price 10000000

# Items that may be sold by private contract
kr-proc onbid items --private-contract Y --sido 경기도 --sgg 성남시
```

### Output and filters

| Option | Meaning |
| --- | --- |
| `--format table\|csv\|json\|ndjson` | Output format (default `table`, aligned for Korean text) |
| `--out PATH` | Write to a file instead of stdout |
| `--limit N` | Stop after N matching records |
| `--columns a,b,c` | Keep only these columns |
| `--keyword K` (repeatable) | Keep records matching any keyword, searched locally |
| `--exclude K` (repeatable) | Drop records matching any keyword |
| `--agency K` / `--region K` | Keep records from an agency / mentioning a region |
| `--min-amount` / `--max-amount` | Amount band in KRW (commas allowed) |
| `--closing-within HOURS` | Bid closes within N hours from now |
| `--open-only` | Drop records whose bid already closed |

Filters marked "sent to the API" (`--search-agency`, `--demand-agency`, `--industry`,
`--min-price`, `--max-price` on `g2b bids`) are forwarded to the portal's
search-condition operation, which reduces the number of calls. The remaining filters run
locally, so they work identically for notices, awards, and auction items.

## Python

```python
from kr_procurement import ApiClient, G2BBidNoticeClient, RecordFilter

with ApiClient() as client:  # reads DATA_GO_KR_API_KEY
    notices = G2BBidNoticeClient(client).iter_notices(
        category="goods", days=3, keyword="의자", max_rows=200
    )
    for notice in RecordFilter(closing_within_hours=24).apply(notices):
        print(notice.notice_no, notice.title, notice.bid_close_dt, notice.estimated_price)
```

```python
from kr_procurement import ApiClient, OnbidClient

with ApiClient() as client:
    items = OnbidClient(client).iter_items(
        property_types=["seized"], sido="서울특별시", max_rows=100
    )
    for item in items:
        # discount_rate() = lowest bid price / appraised value (may exceed 1.0)
        print(item.item_no, item.name, item.min_bid_price, item.discount_rate(), item.detail_url)
```

Award results:

```python
from kr_procurement import ApiClient, G2BAwardClient

with ApiClient() as client:
    for award in G2BAwardClient(client).iter_awards(category="goods", days=7):
        print(award.notice_no, award.winner, award.bid_amount, award.bid_rate)
```

Every client returns generators, so `--limit`-style early exits never download more than
needed. `ApiClient(transport=...)` accepts any `httpx` transport, which is how the test
suite runs entirely offline.

## Behaviour of the data worth knowing

* **Notifications, not history.** The Onbid item-list operations return only items that
  are open for bidding or about to open; awarded, failed and cancelled items disappear.
* **`pvctTrgtYn` is a single value.** Onbid items split into competitive (`N`) and
  private-contract eligible (`Y`) sets; call the client twice to collect both.
* **`prptDivCd` accepts a list**, so several property types can be fetched in one pass.
* **The Onbid detail page needs four identifiers** (`onbidCltrno`, `onbidPbancNo`,
  `pbctNo`, `pbctCdtnNo`). A partial URL returns HTTP 500, so `OnbidItem.detail_url` is
  `None` unless all four are present.
* **Free-tier quotas.** 1,000 calls per day per service. Use `--pace 0.2`, keep `--days`
  small, and prefer the API-side search options when scanning large periods.

## Data sources and attribution

This project is an independent, unofficial client. Data is provided by:

* 조달청 (Public Procurement Service) — 나라장터 입찰공고정보서비스, 낙찰정보서비스
* 한국자산관리공사 (Korea Asset Management Corporation) — 온비드 물건목록 조회서비스

via the [Public Data Portal](https://www.data.go.kr/). All four services are free of
charge and their 이용허락범위 is "제한 없음" (no restriction), as shown on each dataset
page linked in the table above. Please keep the source attribution when you republish
data obtained with this tool, and consult each dataset page for the current terms — the
portal, not this README, is authoritative.

이 프로젝트는 공공데이터포털(data.go.kr)의 공식 오픈API를 사용하는 비공식 클라이언트이며,
조달청과 한국자산관리공사가 운영·보증하는 소프트웨어가 아닙니다.

## Development

```console
python -m pip install -e ".[dev]"
ruff check . && ruff format --check .
pytest --doctest-modules src tests --cov=kr_procurement
```

The suite runs without a network connection or a service key: every HTTP call goes
through `httpx.MockTransport`, and fixtures cover both response envelopes, retries,
pagination, the 7-day split, and the CSV/JSON/table writers.

```
src/kr_procurement/
  client.py    key handling, throttling, retries, envelope parsing, pagination
  g2b.py       KONEPS bid notices and awards, 7-day window splitting
  onbid.py     Onbid real-estate and movable-property items
  models.py    typed records and the portal's string/int/datetime conversions
  filters.py   local keyword/agency/region/amount/closing-time filtering
  export.py    table (wide-character aware), CSV, JSON, NDJSON
  cli.py       argparse CLI: kr-proc g2b bids|awards, kr-proc onbid items
tests/         offline unit tests for all of the above
```

## Roadmap

* `kr-proc g2b plan` — procurement plan and prior-specification (사전규격) services.
* `kr-proc onbid detail` — item detail and bid history operations.
* Optional pandas/Excel output for analysts.
* Publishing to PyPI with signed releases once the API surface is stable at 1.0.

Version 0.1.0 is alpha: the CLI flags are settled, but record fields may still be added.

## Contributing

Issues and pull requests are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md). Please do
not paste your service key, or any personal data obtained through the APIs, into an
issue or a test. Security reports: [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE) © 2026 Donggon Kim. This covers the code in this repository, not the data
it retrieves.

## 한국어 요약

공공데이터포털의 나라장터(입찰공고·낙찰)와 온비드(부동산·동산 공매 물건) 오픈API를
파이썬 라이브러리와 CLI로 감싼 비공식 오픈소스 프로젝트입니다.

* 인증키는 환경변수 `DATA_GO_KR_API_KEY`로만 받습니다.
* 조회 기간은 7일 단위로 자동 분할되어, 30일 조회도 한 번에 요청할 수 있습니다.
* 결과는 표·CSV·JSON·NDJSON으로 내보낼 수 있고, 키워드·기관·금액·마감임박 필터를
  지원합니다.
* 설치: `pip install "git+https://github.com/kdg28447520/kr-procurement-cli.git"`

자세한 한국어 안내는 [README.ko.md](README.ko.md)를 참고하세요.
