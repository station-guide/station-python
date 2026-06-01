from __future__ import annotations

import logging
from dataclasses import dataclass, field

import pytest
import requests

from station_python.client import COUNT_URL, VALUE_URL, Client


@dataclass
class FakeResponse:
    status_code: int
    headers: dict[str, str] = field(default_factory=dict)


class ImmediateExecutor:
    def submit(self, func, *args, **kwargs):
        func(*args, **kwargs)


def test_tracks_count_events_with_default_value():
    client = Client()
    client.set_api_key("test-api-key")
    calls = []

    def post(url, **kwargs):
        calls.append((url, kwargs))
        return FakeResponse(202)

    client._session.post = post

    client.track_count("page_view")

    assert calls == [
        (
            COUNT_URL,
            {
                "json": {"apiKey": "test-api-key", "statName": "page_view", "value": 1},
                "timeout": 2.5,
            },
        )
    ]


def test_tracks_count_events_with_explicit_value():
    client = Client()
    client.set_api_key("test-api-key")
    calls = []

    def post(url, **kwargs):
        calls.append((url, kwargs))
        return FakeResponse(202)

    client._session.post = post

    client.track_count("signup", 3)

    assert calls[0][1]["json"] == {"apiKey": "test-api-key", "statName": "signup", "value": 3}


def test_tracks_value_events():
    client = Client()
    client.set_api_key("test-api-key")
    calls = []

    def post(url, **kwargs):
        calls.append((url, kwargs))
        return FakeResponse(202)

    client._session.post = post

    client.track_value("checkout_total", 24.95)

    assert calls == [
        (
            VALUE_URL,
            {
                "json": {"apiKey": "test-api-key", "statName": "checkout_total", "value": 24.95},
                "timeout": 2.5,
            },
        )
    ]


def test_capture_count_fire_and_forget():
    client = Client()
    client.set_api_key("test-api-key")
    client._executor = ImmediateExecutor()
    calls = []

    def post(url, **kwargs):
        calls.append((url, kwargs))
        return FakeResponse(202)

    client._session.post = post

    client.capture_count("page_view")

    assert calls[0][0] == COUNT_URL


def test_capture_value_fire_and_forget():
    client = Client()
    client.set_api_key("test-api-key")
    client._executor = ImmediateExecutor()
    calls = []

    def post(url, **kwargs):
        calls.append((url, kwargs))
        return FakeResponse(202)

    client._session.post = post

    client.capture_value("api_latency_ms", 142)

    assert calls[0][0] == VALUE_URL


def test_swallows_request_errors_when_debug_disabled(caplog):
    client = Client()

    def post(_url, **_kwargs):
        raise requests.RequestException("network error")

    client._session.post = post

    client.track_count("page_view")

    assert not caplog.records


def test_logs_request_errors_when_debug_enabled(caplog, monkeypatch):
    client = Client()
    client.set_debug(True)
    monkeypatch.setattr(client, "_retry_delay_seconds", lambda: 0)

    def post(_url, **_kwargs):
        raise requests.RequestException("network error")

    client._session.post = post

    with caplog.at_level(logging.WARNING, logger="station_python"):
        client.track_count("page_view")

    assert "[station-python] Failed to send event" in caplog.text


def test_retries_one_transient_network_failure(monkeypatch):
    client = Client()
    monkeypatch.setattr(client, "_retry_delay_seconds", lambda: 0)
    calls = []

    def post(url, **kwargs):
        calls.append((url, kwargs))
        if len(calls) == 1:
            raise requests.RequestException("network error")
        return FakeResponse(202)

    client._session.post = post

    client.track_count("page_view")

    assert len(calls) == 2


def test_retries_one_server_error(monkeypatch):
    client = Client()
    monkeypatch.setattr(client, "_retry_delay_seconds", lambda: 0)
    statuses = [500, 202]
    calls = []

    def post(url, **kwargs):
        calls.append((url, kwargs))
        return FakeResponse(statuses.pop(0))

    client._session.post = post

    client.track_count("page_view")

    assert len(calls) == 2


def test_does_not_retry_client_errors(monkeypatch):
    client = Client()
    monkeypatch.setattr(client, "_retry_delay_seconds", lambda: 0)
    calls = []

    def post(url, **kwargs):
        calls.append((url, kwargs))
        return FakeResponse(400)

    client._session.post = post

    client.track_count("page_view")

    assert len(calls) == 1


def test_backs_off_after_rate_limit_response():
    client = Client()
    calls = []

    def post(url, **kwargs):
        calls.append((url, kwargs))
        return FakeResponse(429, {"Retry-After": "2"})

    client._session.post = post

    client.track_count("page_view")
    client.track_count("page_view")

    assert len(calls) == 1


def test_no_endpoint_override_exists():
    client = Client()

    assert not hasattr(client, "set_endpoint")


def test_track_options_are_not_supported():
    client = Client()

    with pytest.raises(TypeError):
        client.track_count("page_view", 1, {"created_at": "2026-01-01T00:00:00Z"})
