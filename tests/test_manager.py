"""Unit tests for src/manager.py — Step 6.

The LLM is mocked; no API key or network needed.
"""
from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from src import manager
from src.tools import TICKETS


# ─────────────────────────────────────────────
# Fake LLM response objects
# ─────────────────────────────────────────────

class FakeFunction:
    def __init__(self, name, arguments):
        self.name = name
        self.arguments = arguments


class FakeToolCall:
    def __init__(self, call_id, name, arguments):
        self.id = call_id
        self.type = "function"
        self.function = FakeFunction(name, arguments)


class FakeMessage:
    def __init__(self, content=None, tool_calls=None):
        self.role = "assistant"
        self.content = content
        self.tool_calls = tool_calls


class FakeChoice:
    def __init__(self, message):
        self.message = message


class FakeResponse:
    def __init__(self, message):
        self.choices = [FakeChoice(message)]


def _text_response(text: str) -> FakeResponse:
    return FakeResponse(FakeMessage(content=text, tool_calls=None))


def _tool_response(*calls: FakeToolCall) -> FakeResponse:
    return FakeResponse(FakeMessage(content=None, tool_calls=list(calls)))


# ─────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────

def _reset():
    manager.SESSIONS.clear()
    TICKETS.clear()


# ─────────────────────────────────────────────
# Tests
# ─────────────────────────────────────────────

class TestToolSchemas(unittest.TestCase):
    def test_five_tools_declared(self):
        names = {t["function"]["name"] for t in manager.TOOL_SCHEMAS}
        self.assertEqual(
            names,
            {
                "book_ticket", "cancel_ticket", "get_ticket_info",
                "web_search", "search_company_knowledge",
            },
        )

    def test_each_schema_is_well_formed(self):
        for schema in manager.TOOL_SCHEMAS:
            self.assertEqual(schema["type"], "function")
            fn = schema["function"]
            self.assertIn("name", fn)
            self.assertIn("description", fn)
            self.assertIn("parameters", fn)
            self.assertEqual(fn["parameters"]["type"], "object")
            self.assertIn("properties", fn["parameters"])


class TestSimpleResponse(unittest.TestCase):
    def setUp(self):
        _reset()

    def test_no_tool_call_returns_text(self):
        with patch.object(manager, "_call_llm", return_value=_text_response("سلام! چطور کمک کنم؟")):
            import asyncio
            reply = asyncio.run(manager.handle_message("s1", "سلام"))
        self.assertEqual(reply, "سلام! چطور کمک کنم؟")

    def test_history_is_appended(self):
        with patch.object(manager, "_call_llm", return_value=_text_response("ok")):
            import asyncio
            asyncio.run(manager.handle_message("s1", "hello"))
        session = manager.get_session("s1")
        self.assertEqual(len(session.history), 2)
        self.assertEqual(session.history[0]["role"], "user")
        self.assertEqual(session.history[1]["role"], "assistant")


class TestToolCallFlow(unittest.TestCase):
    def setUp(self):
        _reset()

    def test_single_tool_call_then_text(self):
        """LLM calls web_search, gets result, then replies."""
        fake_tool_call = FakeToolCall(
            "call_1", "web_search", json.dumps({"query": "isfahan", "max_results": 2})
        )

        responses = [
            _tool_response(fake_tool_call),
            _text_response("اصفهان شهری زیباست."),
        ]
        call_count = {"n": 0}

        def fake_llm(messages):
            idx = call_count["n"]
            call_count["n"] += 1
            return responses[idx]

        fake_search = lambda **kw: {
            "status": "success",
            "source": "web_search",
            "data": {"results": [], "query": kw["query"]},
        }

        with patch.object(manager, "_call_llm", side_effect=fake_llm), \
             patch.dict(manager.TOOL_DISPATCH, {"web_search": fake_search}):
            import asyncio
            reply = asyncio.run(manager.handle_message("s1", "isfahan?"))

        self.assertEqual(reply, "اصفهان شهری زیباست.")
        self.assertEqual(call_count["n"], 2)

    def test_booking_tool_call(self):
        """Full booking: tool call → text."""
        args = {
            "origin": "tehran", "destination": "mashhad",
            "travel_date": "2027-06-15",
            "full_name": "Ali Rezaei",
            "national_id": "0012345678",
            "phone": "09123456789",
        }
        fake_tc = FakeToolCall("call_1", "book_ticket", json.dumps(args))

        with patch.object(
            manager, "_call_llm",
            side_effect=[
                _tool_response(fake_tc),
                _text_response("بلیت شما با موفقیت رزرو شد."),
            ],
        ):
            import asyncio
            reply = asyncio.run(manager.handle_message("s1", "book tehran to mashhad"))
        self.assertIn("موفقیت", reply)
        self.assertEqual(len(TICKETS), 1)  # real booking happened

    def test_unknown_tool_is_handled(self):
        fake_tc = FakeToolCall("call_1", "nonexistent_tool", "{}")
        with patch.object(
            manager, "_call_llm",
            side_effect=[
                _tool_response(fake_tc),
                _text_response("done"),
            ],
        ):
            import asyncio
            reply = asyncio.run(manager.handle_message("s1", "x"))
        self.assertEqual(reply, "done")

    def test_tool_error_is_reported_to_llm(self):
        """Bad args → tool returns error → LLM sees it and replies."""
        fake_tc = FakeToolCall(
            "call_1", "book_ticket", json.dumps({"origin": "tehran"})  # missing args
        )
        captured_messages: list[list] = []

        def fake_llm(messages):
            captured_messages.append(messages)
            if len(captured_messages) == 1:
                return _tool_response(fake_tc)
            return _text_response("need more info")

        with patch.object(manager, "_call_llm", side_effect=fake_llm):
            import asyncio
            asyncio.run(manager.handle_message("s1", "x"))

        # second call must include a tool response with error
        second_msgs = captured_messages[1]
        tool_msg = [m for m in second_msgs if m.get("role") == "tool"][0]
        payload = json.loads(tool_msg["content"])
        self.assertEqual(payload["status"], "error")

    def test_tool_call_limit_enforced(self):
        """LLM keeps calling tools → loop stops at MAX_TOOL_CALLS."""
        fake_tc = FakeToolCall("call_x", "web_search", json.dumps({"query": "x"}))
        # Always return the same tool call
        with patch.object(manager, "_call_llm", return_value=_tool_response(fake_tc)), \
             patch.dict(manager.TOOL_DISPATCH, {"web_search": lambda **kw: {"status": "success"}}):
            import asyncio
            reply = asyncio.run(manager.handle_message("s1", "loop"))
        self.assertIn("مراحل مجاز", reply)

    def test_invalid_json_in_tool_args(self):
        fake_tc = FakeToolCall("call_1", "web_search", "not-valid-json")
        with patch.object(
            manager, "_call_llm",
            side_effect=[
                _tool_response(fake_tc),
                _text_response("done"),
            ],
        ), patch.dict(manager.TOOL_DISPATCH, {"web_search": lambda **kw: {"status": "success"}}):
            import asyncio
            reply = asyncio.run(manager.handle_message("s1", "x"))
        self.assertEqual(reply, "done")

    def test_llm_exception_falls_back(self):
        with patch.object(manager, "_call_llm", side_effect=RuntimeError("boom")):
            import asyncio
            reply = asyncio.run(manager.handle_message("s1", "hi"))
        self.assertIn("خطا", reply)


class TestHistoryTruncation(unittest.TestCase):
    def setUp(self):
        _reset()

    def test_history_limited(self):
        session = manager.get_session("s1")
        # seed 50 user/assistant pairs
        for i in range(50):
            session.history.append({"role": "user", "content": f"u{i}"})
            session.history.append({"role": "assistant", "content": f"a{i}"})

        captured: list[list] = []

        def fake_llm(messages):
            captured.append(messages)
            return _text_response("ok")

        with patch.object(manager, "_call_llm", side_effect=fake_llm):
            import asyncio
            asyncio.run(manager.handle_message("s1", "new"))

        # 1 system + 20 history + 1 new user = 22
        self.assertEqual(len(captured[0]), 22)
        self.assertEqual(captured[0][0]["role"], "system")
class FakeStep:
    def __init__(self, name, type=None):
        self.name = name
        self.type = type
        self.input = None
        self.output = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False


class TestStepFactory(unittest.TestCase):
    def setUp(self):
        _reset()

    def test_step_created_for_tool_call(self):
        fake_tc = FakeToolCall("call_1", "web_search", json.dumps({"query": "x"}))
        created = []

        def step_factory(name, args):
            created.append(name)
            return FakeStep(name=name, type="tool")

        with patch.object(
            manager, "_call_llm",
            side_effect=[
                _tool_response(fake_tc),
                _text_response("done"),
            ],
        ), patch.dict(manager.TOOL_DISPATCH, {"web_search": lambda **kw: {"status": "success", "source": "web_search", "data": {"results": []}}}):
            import asyncio
            asyncio.run(manager.handle_message("s1", "x", step_factory=step_factory))

        self.assertEqual(created, ["web_search"])

    def test_step_output_is_set(self):
        fake_tc = FakeToolCall("call_1", "web_search", json.dumps({"query": "x"}))
        steps = []

        def step_factory(name, args):
            s = FakeStep(name=name, type="tool")
            steps.append(s)
            return s

        with patch.object(
            manager, "_call_llm",
            side_effect=[_tool_response(fake_tc), _text_response("done")],
        ), patch.dict(manager.TOOL_DISPATCH, {"web_search": lambda **kw: {"status": "success", "source": "web_search", "data": {"results": [1, 2]}}}):
            import asyncio
            asyncio.run(manager.handle_message("s1", "x", step_factory=step_factory))

        self.assertEqual(len(steps), 1)
        self.assertIn("OK", steps[0].output)
        self.assertIn("2", steps[0].output)

if __name__ == "__main__":
    unittest.main(verbosity=2)