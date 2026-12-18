"""Exception types used across the package."""

from __future__ import annotations


class KrProcurementError(Exception):
    """Base class for every error raised by :mod:`kr_procurement`."""


class ConfigError(KrProcurementError):
    """Raised when configuration is missing or invalid (for example, no API key)."""


class TransportError(KrProcurementError):
    """Raised when the remote API cannot be reached, or keeps failing after retries."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class ApiError(KrProcurementError):
    """Raised when the data portal answers with a non-success result code.

    The portal reports most problems inside a 200 response (``resultCode``), and
    some (an unknown operation, a rejected key) in a separate gateway envelope.
    Both surface here as ``ApiError`` so callers only handle one exception type.
    """

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        result_msg: str | None = None,
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.result_msg = result_msg
        self.status_code = status_code
