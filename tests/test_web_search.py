"""Unit tests for tools.web_search — Step 5.

These tests mock the Tavily client, so no API key or network is needed.
"""
from __future__ import annotations

import sys
import types
import unittest
from unittest.mock import MagicMock, patch

from src import config as config_module


def _set_key(key: str | None):
    config_module.settings.TAVILY_API_KEY = key


class _FakeTavilyClient:
    """Fake TavilyClient that returns a canned response."""

    def __init__(self, api_key=None):
        self.api_key = api_key
        self.calls = []

    def search(self, **kwargs):
        self.calls.append(kwargs)
        return {
            "results": [
                {
                    "title": "جاهای دیدنی اصفهان",
                    "url": "https://example.com/isfahan",
                    "content": "اصفهان شهری تاریخی با جاذبه‌های فراوان...",
                    "score": 0.92,
                },
                {
                    "title": "هوای اصفهان",
                    "url": "https://example.com/weather",
                    "content": "دمای هوای اصفهان امروز ۲۵ درجه...",
                    "score": 0.81,
                },
            ]
        }


class _RaisingTavilyClient:
    def __init__(self, exc: Exception):
        self._exc = exc

    def search(self, **kwargs):
        raise self._exc


def _inject_fake_tavily(client_factory):
    """Patch `tavily.TavilyClient` for the duration of a test."""
    fake_module = types.ModuleType("tavily")
    fake_module.TavilyClient = client_factory
    return patch.dict(sys.modules, {"tavily": fake_module})


class TestWebSearch(unittest.TestCase):
    def tearDown(self):
        _set_key(None)

    # ─── config / input validation ───

    def test_empty_query(self):
        from src.tools import web_search
        r = web_search(query="")
        self.assertEqual(r["status"], "error")
        self.assertEqual(r["error_code"], "EMPTY_QUERY")

    def test_whitespace_query(self):
        from src.tools import web_search
        r = web_search(query="   ")
        self.assertEqual(r["error_code"], "EMPTY_QUERY")

    def test_missing_api_key(self):
        from src.tools import web_search
        _set_key(None)
        r = web_search(query="isfahan attractions")
        self.assertEqual(r["status"], "error")
        self.assertEqual(r["error_code"], "MISSING_API_KEY")

    # ─── successful search ───

    def test_successful_search(self):
        from src.tools import web_search
        _set_key("tvly-fake")
        fake_client = _FakeTavilyClient()
        with _inject_fake_tavily(lambda api_key=None: fake_client):
            r = web_search(query="جاهای دیدنی اصفهان", max_results=3)
        self.assertEqual(r["status"], "success")
        self.assertEqual(r["source"], "web_search")
        self.assertEqual(len(r["data"]["results"]), 2)
        self.assertEqual(r["data"]["results"][0]["url"], "https://example.com/isfahan")
        self.assertEqual(r["data"]["results"][0]["score"], 0.92)
        self.assertEqual(fake_client.calls[0]["max_results"], 3)
        self.assertEqual(fake_client.calls[0]["search_depth"], "basic")

    def test_max_results_clamped_upper(self):
        from src.tools import web_search
        _set_key("tvly-fake")
        fake_client = _FakeTavilyClient()
        with _inject_fake_tavily(lambda api_key=None: fake_client):
            web_search(query="anything", max_results=50)
        self.assertEqual(fake_client.calls[0]["max_results"], 10)

    def test_max_results_clamped_lower(self):
        from src.tools import web_search
        _set_key("tvly-fake")
        fake_client = _FakeTavilyClient()
        with _inject_fake_tavily(lambda api_key=None: fake_client):
            web_search(query="anything", max_results=0)
        self.assertEqual(fake_client.calls[0]["max_results"], 1)

    # ─── empty results ───

    def test_empty_results(self):
        from src.tools import web_search
        _set_key("tvly-fake")

        class _EmptyClient:
            def __init__(self, api_key=None): pass
            def search(self, **kw): return {"results": []}

        with _inject_fake_tavily(_EmptyClient):
            r = web_search(query="no-such-topic-xyz")
        self.assertEqual(r["status"], "success")
        self.assertEqual(r["data"]["results"], [])

    # ─── errors ───

    def test_rate_limit_returns_error(self):
        from src.tools import web_search
        _set_key("tvly-fake")

        with _inject_fake_tavily(lambda api_key=None: _RaisingTavilyClient(
            Exception("429 Too Many Requests")
        )):
            with patch("time.sleep", return_value=None):
                r = web_search(query="anything")

        self.assertEqual(r["status"], "error")
        self.assertEqual(r["error_code"], "RATE_LIMITED")

    def test_timeout_returns_error(self):
        from src.tools import web_search
        _set_key("tvly-fake")

        with _inject_fake_tavily(lambda api_key=None: _RaisingTavilyClient(
            TimeoutError("connection timed out")
        )):
            r = web_search(query="anything")

        self.assertEqual(r["status"], "error")
        self.assertEqual(r["error_code"], "TIMEOUT")

    def test_generic_failure(self):
        from src.tools import web_search
        _set_key("tvly-fake")

        with _inject_fake_tavily(lambda api_key=None: _RaisingTavilyClient(
            Exception("server exploded")
        )):
            r = web_search(query="anything")

        self.assertEqual(r["status"], "error")
        self.assertEqual(r["error_code"], "SEARCH_FAILED")

    def test_rate_limit_retries_once(self):
        """First call raises 429, second succeeds → overall success."""
        from src.tools import web_search
        _set_key("tvly-fake")

        calls = {"n": 0}

        class _FlakyClient:
            def __init__(self, api_key=None): pass
            def search(self, **kw):
                calls["n"] += 1
                if calls["n"] == 1:
                    raise Exception("429 rate limit")
                return {"results": [{"title": "ok", "url": "u", "content": "c"}]}

        with _inject_fake_tavily(_FlakyClient):
            with patch("time.sleep", return_value=None):
                r = web_search(query="anything")

        self.assertEqual(r["status"], "success")
        self.assertEqual(calls["n"], 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)