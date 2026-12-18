# Changelog

All notable changes to this project are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project adheres to
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Planned

* Procurement plan and prior-specification (사전규격) operations.
* Onbid item detail and bid history operations.
* Optional Excel output.

## [0.1.0] — 2026-12-19

First public release. Alpha: the CLI flags are settled, record fields may still be added.

### Added

* `ApiClient` for `apis.data.go.kr`: service-key normalisation, request pacing,
  retry with exponential backoff, and parsing of both response envelopes (service-level
  `resultCode` and gateway-level `OpenAPI_ServiceResponse`).
* `G2BBidNoticeClient` — KONEPS bid notices for goods, services, construction and foreign
  procurement, including the portal's search-condition operations.
* `G2BAwardClient` — KONEPS opening and award results (winner, amount, award rate).
* `OnbidClient` — Onbid real-estate and movable-property auction item lists, with the
  four-identifier detail URL.
* Automatic splitting of queries into the 7-day windows the portal has required since
  2026-11-10, with cross-window de-duplication.
* `RecordFilter` — keyword, exclusion, agency, region, amount band, closing-within and
  open-only filters that work on every record type.
* Export to an aligned table (East Asian width aware), CSV, JSON and NDJSON.
* `kr-proc` / `kr-procurement` CLI: `g2b bids`, `g2b awards`, `onbid items`.
* Offline test suite (pytest, `httpx.MockTransport`), doctests, and a GitHub Actions
  workflow running lint, tests on Python 3.10–3.13, and a package build.
