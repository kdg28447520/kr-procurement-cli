"""Fixtures shared by the test suite."""

from __future__ import annotations

import httpx
import pytest

from helpers import BID_ROW, Recorder, envelope
from kr_procurement.client import ApiClient


@pytest.fixture
def recorder() -> Recorder:
    return Recorder(envelope([BID_ROW]))


@pytest.fixture
def recorded_client(recorder: Recorder) -> ApiClient:
    client = ApiClient(api_key="test-key", transport=httpx.MockTransport(recorder))
    yield client
    client.close()
