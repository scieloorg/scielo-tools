from unittest.mock import patch

import requests
from django.test import SimpleTestCase, override_settings
from tenacity import RetryError

from core.utils.fetch_data import NonRetryableError, RetryableError, fetch_data


class _Response:
    def __init__(self, status_code=200, content=b"ok", payload=None):
        self.status_code = status_code
        self.content = content
        self._payload = payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(response=self)

    def json(self):
        return self._payload


@override_settings(FETCH_DATA_TIMEOUT=4)
class FetchDataTests(SimpleTestCase):
    def test_returns_content_with_settings_timeout(self):
        response = _Response(content=b"body")
        with patch("core.utils.fetch_data.requests.get", return_value=response) as get:
            self.assertEqual(fetch_data("https://example.test/a"), b"body")
        get.assert_called_once_with(
            "https://example.test/a",
            headers=None,
            params=None,
            timeout=4,
            verify=False,
        )

    def test_returns_json(self):
        response = _Response(payload={"ok": True})
        with patch("core.utils.fetch_data.requests.get", return_value=response):
            self.assertEqual(
                fetch_data("https://example.test/a", json=True),
                {"ok": True},
            )

    def test_client_error_is_not_retried(self):
        response = _Response(status_code=404)
        with patch("core.utils.fetch_data.requests.get", return_value=response) as get:
            with self.assertRaises(NonRetryableError):
                fetch_data("https://example.test/missing")
        self.assertEqual(get.call_count, 1)

    def test_invalid_url_is_not_retried(self):
        with patch(
            "core.utils.fetch_data.requests.get",
            side_effect=requests.exceptions.MissingSchema("no scheme"),
        ) as get:
            with self.assertRaises(NonRetryableError):
                fetch_data("not-a-url")
        self.assertEqual(get.call_count, 1)

    def test_timeout_retries_then_succeeds(self):
        response = _Response(content=b"later")
        with (
            patch(
                "core.utils.fetch_data.requests.get",
                side_effect=[requests.exceptions.Timeout("slow"), response],
            ) as get,
            patch("tenacity.nap.time.sleep"),
        ):
            self.assertEqual(fetch_data("https://example.test/slow"), b"later")
        self.assertEqual(get.call_count, 2)

    def test_server_error_stops_after_five_attempts(self):
        response = _Response(status_code=503)
        with (
            patch("core.utils.fetch_data.requests.get", return_value=response) as get,
            patch("tenacity.nap.time.sleep"),
        ):
            with self.assertRaises(RetryError) as raised:
                fetch_data("https://example.test/down")
        self.assertEqual(get.call_count, 5)
        self.assertIsInstance(raised.exception.last_attempt.exception(), RetryableError)
