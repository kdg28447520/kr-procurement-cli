"""HTTP plumbing shared by every client.

Responsibilities kept in one place, so the table-specific modules stay small:

* reading the service key from the environment and normalising it,
* pacing requests and retrying transient failures,
* unpacking the data portal's response envelope (including its gateway-level
  error envelope) into a :class:`Page`,
* walking pages until ``totalCount`` is reached.
"""

from __future__ import annotations

import logging
import os
import time
import urllib.parse
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Any

import httpx

from .errors import ApiError, ConfigError, TransportError

LOGGER = logging.getLogger("kr_procurement")

#: Environment variable holding the data.go.kr service key.  This is the only
#: place a key is read from; no key ever lands in the repository.
API_KEY_ENV = "DATA_GO_KR_API_KEY"

DATA_PORTAL_BASE_URL = "https://apis.data.go.kr"
G2B_BASE_URL = f"{DATA_PORTAL_BASE_URL}/1230000"
ONBID_BASE_URL = f"{DATA_PORTAL_BASE_URL}/B010003"

DEFAULT_USER_AGENT = "kr-procurement-cli/0.1.0 (+https://github.com/kdg28447520/kr-procurement-cli)"

#: Result codes the portal uses for "ok".  Everything else is an error, except
#: ``03`` (NODATA), which simply means the page has no rows.
SUCCESS_CODES = frozenset({"00", "0"})
NO_DATA_CODE = "03"
RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})

MAX_ROWS_PER_PAGE = 999
MAX_PAGES = 10_000


def normalise_api_key(value: str | None) -> str:
    """Validate and normalise a service key.

    The portal issues the same key in two forms: an already percent-encoded
    ("Encoding") key and a plain ("Decoding") one.  HTTP clients encode query
    parameters again, so an encoded key would be double-encoded and rejected.
    Decoding once here makes both forms work.
    """
    key = (value or "").strip()
    if not key:
        raise ConfigError(
            f"No data.go.kr service key found. Set the {API_KEY_ENV} environment variable "
            "(copy .env.example to .env, or export it in your shell). "
            "Issue a key at https://www.data.go.kr/ after applying for the APIs "
            "listed in README.md."
        )
    return urllib.parse.unquote(key)


def _to_int(value: Any, default: int = 0) -> int:
    try:
        return int(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return default


def _as_rows(value: Any) -> list[dict[str, Any]]:
    """Normalise ``body.items`` which may be a list, a dict of one row, or ''."""
    if value is None or value == "" or value == {}:
        return []
    if isinstance(value, Mapping):
        if "item" in value:
            return _as_rows(value["item"])
        return [dict(value)]
    if isinstance(value, list):
        return [dict(entry) for entry in value if isinstance(entry, Mapping)]
    return []


@dataclass(frozen=True)
class Page:
    """One page of results, already unpacked from the response envelope."""

    items: tuple[dict[str, Any], ...]
    page_no: int = 1
    num_of_rows: int = 0
    total_count: int = 0

    @property
    def is_empty(self) -> bool:
        return not self.items


def parse_page(payload: Any, *, requested_page: int = 1, requested_rows: int = 0) -> Page:
    """Unpack a data.go.kr response into a :class:`Page`, or raise :class:`ApiError`.

    Two error shapes exist in the wild and both are handled: a service-level
    ``header.resultCode`` inside an HTTP 200 body, and a gateway-level
    ``OpenAPI_ServiceResponse`` envelope (usually HTTP 400).
    """
    if not isinstance(payload, Mapping):
        raise ApiError("Unexpected response: the body is not a JSON object.")

    gateway = payload.get("OpenAPI_ServiceResponse")
    if isinstance(gateway, Mapping):
        header = gateway.get("cmmMsgHeader") or {}
        message = (
            header.get("returnAuthMsg")
            or header.get("errMsg")
            or "The data portal rejected the request."
        )
        raise ApiError(
            str(message),
            code=str(header.get("returnReasonCode") or "") or None,
            result_msg=str(header.get("errMsg") or "") or None,
        )

    envelope = payload.get("response", payload)
    if not isinstance(envelope, Mapping):
        raise ApiError("Unexpected response: missing the response envelope.")

    header = envelope.get("header") or {}
    code = str(header.get("resultCode", "")).strip()
    message = str(header.get("resultMsg", "")).strip()

    if code and code not in SUCCESS_CODES and code != NO_DATA_CODE:
        raise ApiError(
            f"The data portal returned an error (resultCode={code}): {message or 'no message'}",
            code=code,
            result_msg=message or None,
        )

    body = envelope.get("body") or {}
    if not isinstance(body, Mapping):
        body = {}
    items = _as_rows(body.get("items")) if code != NO_DATA_CODE else []
    return Page(
        items=tuple(items),
        page_no=_to_int(body.get("pageNo"), requested_page) or requested_page,
        num_of_rows=_to_int(body.get("numOfRows"), requested_rows) or requested_rows,
        total_count=_to_int(body.get("totalCount"), len(items)),
    )


class ApiClient:
    """Small JSON client for ``apis.data.go.kr``.

    The service key comes from ``DATA_GO_KR_API_KEY`` when ``api_key`` is not
    passed explicitly::

        client = ApiClient()
        page = client.get_page(
            "https://apis.data.go.kr/1230000/ad/BidPublicInfoService",
            "getBidPblancListInfoThng",
            {"inqryDiv": "1", "inqryBgnDt": "202601010000", "inqryEndDt": "202601072359"},
            format_params={"type": "json"},
        )
    """

    def __init__(
        self,
        api_key: str | None = None,
        *,
        timeout: float = 20.0,
        max_retries: int = 2,
        retry_backoff: float = 1.0,
        min_interval: float = 0.0,
        transport: httpx.BaseTransport | None = None,
        user_agent: str = DEFAULT_USER_AGENT,
        sleep: Any = time.sleep,
        clock: Any = time.monotonic,
    ) -> None:
        self._api_key = normalise_api_key(
            api_key if api_key is not None else os.environ.get(API_KEY_ENV)
        )
        self.max_retries = max(0, int(max_retries))
        self.retry_backoff = max(0.0, float(retry_backoff))
        self.min_interval = max(0.0, float(min_interval))
        self._sleep = sleep
        self._clock = clock
        self._last_request_at: float | None = None
        self._http = httpx.Client(
            timeout=timeout,
            transport=transport,
            follow_redirects=True,
            headers={"User-Agent": user_agent, "Accept": "application/json"},
        )

    def __repr__(self) -> str:
        return f"ApiClient(api_key=***, base_pacing={self.min_interval}s)"

    @property
    def has_api_key(self) -> bool:
        """True when a service key was configured (the key itself is never exposed)."""
        return bool(self._api_key)

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> ApiClient:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    # -- requests ---------------------------------------------------------

    def _throttle(self) -> None:
        if self.min_interval <= 0:
            self._last_request_at = self._clock()
            return
        now = self._clock()
        if self._last_request_at is not None:
            wait = self.min_interval - (now - self._last_request_at)
            if wait > 0:
                self._sleep(wait)
                now = self._clock()
        self._last_request_at = now

    def _send(self, url: str, params: Mapping[str, Any]) -> httpx.Response:
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            self._throttle()
            try:
                response = self._http.get(url, params=dict(params))
            except httpx.HTTPError as exc:  # connection reset, timeout, ...
                last_error = exc
                LOGGER.debug("attempt %d/%d failed: %s", attempt + 1, self.max_retries + 1, exc)
            else:
                if response.status_code in RETRYABLE_STATUS:
                    last_error = TransportError(
                        f"HTTP {response.status_code} from {url}", status_code=response.status_code
                    )
                    LOGGER.debug(
                        "attempt %d/%d got HTTP %d",
                        attempt + 1,
                        self.max_retries + 1,
                        response.status_code,
                    )
                elif response.status_code >= 400:
                    raise TransportError(
                        f"HTTP {response.status_code} from {url}", status_code=response.status_code
                    )
                else:
                    return response
            if attempt < self.max_retries:
                delay = self.retry_backoff * (2**attempt)
                if delay > 0:
                    self._sleep(delay)
        raise TransportError(
            f"{url} did not answer after {self.max_retries + 1} attempt(s): {last_error}"
        )

    def get_page(
        self,
        base_url: str,
        operation: str,
        params: Mapping[str, Any] | None = None,
        *,
        page_no: int = 1,
        num_of_rows: int = 100,
        format_params: Mapping[str, str] | None = None,
    ) -> Page:
        """Fetch one page of ``operation`` and return it unpacked."""
        rows = max(1, min(int(num_of_rows), MAX_ROWS_PER_PAGE))
        url = f"{base_url.rstrip('/')}/{operation.lstrip('/')}"
        query: dict[str, Any] = dict(params or {})
        query["serviceKey"] = self._api_key
        query["pageNo"] = page_no
        query["numOfRows"] = rows
        if format_params:
            query.update(format_params)

        response = self._send(url, query)
        try:
            payload = response.json()
        except ValueError as exc:
            snippet = response.text[:200].replace("\n", " ")
            raise TransportError(
                f"{url} returned a non-JSON body (HTTP {response.status_code}): {snippet}",
                status_code=response.status_code,
            ) from exc
        return parse_page(payload, requested_page=page_no, requested_rows=rows)

    def iter_pages(
        self,
        base_url: str,
        operation: str,
        params: Mapping[str, Any] | None = None,
        *,
        num_of_rows: int = 100,
        format_params: Mapping[str, str] | None = None,
        max_rows: int | None = None,
    ) -> Iterator[Page]:
        """Yield pages until ``totalCount`` is reached (or ``max_rows`` is collected)."""
        page_no = 1
        seen = 0
        while page_no <= MAX_PAGES:
            page = self.get_page(
                base_url,
                operation,
                params,
                page_no=page_no,
                num_of_rows=num_of_rows,
                format_params=format_params,
            )
            if page.is_empty:
                return
            yield page
            seen += len(page.items)
            if max_rows is not None and seen >= max_rows:
                return
            if seen >= page.total_count:
                return
            page_no += 1
        raise TransportError(
            f"{operation} pagination passed {MAX_PAGES} pages; stopping to avoid a runaway loop."
        )

    def collect(
        self,
        base_url: str,
        operation: str,
        params: Mapping[str, Any] | None = None,
        *,
        num_of_rows: int = 100,
        format_params: Mapping[str, str] | None = None,
        max_rows: int | None = None,
    ) -> list[dict[str, Any]]:
        """Return every row for a query as a flat list."""
        rows: list[dict[str, Any]] = []
        for page in self.iter_pages(
            base_url,
            operation,
            params,
            num_of_rows=num_of_rows,
            format_params=format_params,
            max_rows=max_rows,
        ):
            rows.extend(page.items)
            if max_rows is not None and len(rows) >= max_rows:
                return rows[:max_rows]
        return rows
