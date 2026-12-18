"""kr-procurement — Python client and CLI for Korean public procurement open data.

Wraps three families of data.go.kr services:

* KONEPS (나라장터) bid notices and award results, from the Public Procurement Service,
* Onbid (온비드) real-estate and movable-property auction item lists, from KAMCO.

The package never stores a credential: the service key is read from the
``DATA_GO_KR_API_KEY`` environment variable.
"""

from __future__ import annotations

from .client import (
    API_KEY_ENV,
    G2B_BASE_URL,
    ONBID_BASE_URL,
    ApiClient,
    Page,
    parse_page,
)
from .errors import ApiError, ConfigError, KrProcurementError, TransportError
from .filters import RecordFilter
from .g2b import G2BAwardClient, G2BBidNoticeClient, iter_date_windows, resolve_window
from .models import Award, BidNotice, OnbidItem
from .onbid import OnbidClient

__version__ = "0.1.0"

__all__ = [
    "API_KEY_ENV",
    "G2B_BASE_URL",
    "ONBID_BASE_URL",
    "ApiClient",
    "ApiError",
    "Award",
    "BidNotice",
    "ConfigError",
    "G2BAwardClient",
    "G2BBidNoticeClient",
    "KrProcurementError",
    "OnbidClient",
    "OnbidItem",
    "Page",
    "RecordFilter",
    "TransportError",
    "__version__",
    "iter_date_windows",
    "parse_page",
    "resolve_window",
]
