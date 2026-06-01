from __future__ import annotations

import logging
import os
import random
import time
from concurrent.futures import ThreadPoolExecutor
from email.utils import parsedate_to_datetime
from typing import Literal

import requests
from requests.adapters import HTTPAdapter

EventType = Literal["count", "value"]

API_URI = "https://api.station.guide"
COUNT_URL = f"{API_URI}/v1/events/count"
VALUE_URL = f"{API_URI}/v1/events/value"
DEFAULT_TIMEOUT_SECONDS = 2.5
DEFAULT_RETRY_AFTER_SECONDS = 1.0

logger = logging.getLogger("station_python")


class Client:
    def __init__(self) -> None:
        self.api_key = os.environ.get("STATION_API_KEY", "")
        self.debug = False
        self._pause_requests_until = 0.0
        self._session = requests.Session()
        adapter = HTTPAdapter(pool_connections=10, pool_maxsize=10, max_retries=0)
        self._session.mount("https://", adapter)
        self._session.mount("http://", adapter)
        self._executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="station-python")

    def set_api_key(self, api_key: str) -> None:
        self.api_key = api_key
        self._pause_requests_until = 0.0

    def set_debug(self, enabled: bool) -> None:
        self.debug = enabled

    def track_count(self, stat_name: str, value: float = 1) -> None:
        self._send_event("count", stat_name, value)

    def track_value(self, stat_name: str, value: float) -> None:
        self._send_event("value", stat_name, value)

    def capture_count(self, stat_name: str, value: float = 1) -> None:
        self._executor.submit(self.track_count, stat_name, value)

    def capture_value(self, stat_name: str, value: float) -> None:
        self._executor.submit(self.track_value, stat_name, value)

    def close(self) -> None:
        self._executor.shutdown(wait=True)
        self._session.close()

    def _send_event(self, event_type: EventType, stat_name: str, value: float) -> None:
        if self._is_paused():
            self._log_debug("[station-python] Event skipped while backing off after rate limit")
            return

        try:
            response = self._post_event(event_type, stat_name, value)
        except requests.RequestException as error:
            self._retry_or_log(event_type, stat_name, value, error)
            return

        if self._handle_response(response):
            return

        if response.status_code >= 500:
            self._retry_or_log(event_type, stat_name, value, None)

    def _retry_or_log(
        self,
        event_type: EventType,
        stat_name: str,
        value: float,
        error: Exception | None,
    ) -> None:
        time.sleep(self._retry_delay_seconds())

        if self._is_paused():
            return

        try:
            response = self._post_event(event_type, stat_name, value)
        except requests.RequestException as retry_error:
            self._handle_error(retry_error)
            return

        if self._handle_response(response):
            return

        if response.status_code >= 500:
            self._handle_error(error or RuntimeError(f"Station returned HTTP {response.status_code}"))

    def _post_event(self, event_type: EventType, stat_name: str, value: float) -> requests.Response:
        return self._session.post(
            COUNT_URL if event_type == "count" else VALUE_URL,
            json={"apiKey": self.api_key, "statName": stat_name, "value": value},
            timeout=DEFAULT_TIMEOUT_SECONDS,
        )

    def _handle_response(self, response: requests.Response) -> bool:
        if response.status_code == 429:
            self._pause_requests_until = time.time() + self._retry_after_seconds(response)
            self._log_debug("[station-python] Rate limited by Station; backing off")
            return True

        if 400 <= response.status_code < 500:
            self._handle_error(RuntimeError(f"Station returned HTTP {response.status_code}"))
            return True

        return response.status_code < 500

    def _retry_after_seconds(self, response: requests.Response) -> float:
        retry_after = response.headers.get("Retry-After")
        if retry_after is None:
            return DEFAULT_RETRY_AFTER_SECONDS

        try:
            return max(0.0, float(retry_after))
        except ValueError:
            pass

        try:
            retry_at = parsedate_to_datetime(retry_after).timestamp()
        except (TypeError, ValueError):
            return DEFAULT_RETRY_AFTER_SECONDS

        return max(0.0, retry_at - time.time())

    def _is_paused(self) -> bool:
        return time.time() < self._pause_requests_until

    def _retry_delay_seconds(self) -> float:
        return random.uniform(0.025, 0.1)

    def _handle_error(self, error: Exception) -> None:
        self._log_debug("[station-python] Failed to send event", error)

    def _log_debug(self, message: str, error: Exception | None = None) -> None:
        if not self.debug:
            return
        if error is None:
            logger.warning(message)
        else:
            logger.warning("%s: %s", message, error)


default_client = Client()


def set_api_key(api_key: str) -> None:
    default_client.set_api_key(api_key)


def set_debug(enabled: bool) -> None:
    default_client.set_debug(enabled)


def track_count(stat_name: str, value: float = 1) -> None:
    default_client.track_count(stat_name, value)


def track_value(stat_name: str, value: float) -> None:
    default_client.track_value(stat_name, value)


def capture_count(stat_name: str, value: float = 1) -> None:
    default_client.capture_count(stat_name, value)


def capture_value(stat_name: str, value: float) -> None:
    default_client.capture_value(stat_name, value)


def close() -> None:
    default_client.close()
