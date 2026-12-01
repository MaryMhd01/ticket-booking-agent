"""Agent orchestration: LLM + function calling + session state.

Flow per user message:
  1. Append user message to session history.
  2. Build messages = [system prompt with today] + history (last N).
  3. Call LLM with tool schemas.
  4. If tool_calls returned → execute each → append tool results → loop.
  5. When LLM returns plain text → append to history → return to user.
  6. Hard cap: 5 tool calls per user message.
"""
from __future__ import annotations

import json
from typing import Any, Optional

from src.config import settings
from src.logging_config import get_logger
from src.models import SessionState
from src.tools import TOOL_DISPATCH
from src.utils import today_iso
from prompts import build_system_prompt

logger = get_logger(__name__)

# ─────────────────────────────────────────────
# Constants
# ─────────────────────────────────────────────

MAX_TOOL_CALLS = 5
MAX_HISTORY_MESSAGES = 20   # last N messages kept in context
LLM_TEMPERATURE = 0.2
LLM_MAX_TOKENS = 1024


# ─────────────────────────────────────────────
# Tool schemas (OpenAI / Groq compatible)
# ─────────────────────────────────────────────

TOOL_SCHEMAS: list[dict] = [
    {
        "type": "function",
        "function": {
            "name": "book_ticket",
            "description": (
                "Reserve a new domestic Iranian travel ticket. "
                "Only call AFTER collecting all required fields, showing the "
                "user a summary with the final price, and receiving explicit "
                "confirmation. Never call twice for the same request."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "origin": {
                        "type": "string",
                        "description": "Origin city (English or Persian), e.g. 'tehran' or 'تهران'.",
                    },
                    "destination": {
                        "type": "string",
                        "description": "Destination city (English or Persian), e.g. 'mashhad' or 'مشهد'.",
                    },
                    "travel_date": {
                        "type": "string",
                        "description": "Travel date in ISO YYYY-MM-DD format.",
                    },
                    "full_name": {
                        "type": "string",
                        "description": "Passenger's full name (at least 3 characters).",
                    },
                    "national_id": {
                        "type": "string",
                        "description": "Passenger's national ID, exactly 10 digits.",
                    },
                    "phone": {
                        "type": "string",
                        "description": "Passenger's mobile number, 11 digits starting with 09.",
                    },
                    "preferences": {
                        "type": "string",
                        "description": "Optional passenger preferences or special requests.",
                    },
                },
                "required": [
                    "origin", "destination", "travel_date",
                    "full_name", "national_id", "phone",
                ],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "cancel_ticket",
            "description": (
                "Cancel an existing ticket and calculate refund. "
                "Before calling: call get_ticket_info, show the ticket and "
                "refund amount to the user, and get explicit confirmation."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "ticket_id": {
                        "type": "string",
                        "description": "Ticket ID, format TRV-YYYYMMDD-XXXX.",
                    },
                    "national_id": {
                        "type": "string",
                        "description": "National ID used at booking time (10 digits).",
                    },
                },
                "required": ["ticket_id", "national_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_ticket_info",
            "description": (
                "Retrieve an existing ticket's details by ticket_id + national_id. "
                "Use before any cancellation to show the user what they are cancelling."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "ticket_id": {"type": "string"},
                    "national_id": {"type": "string"},
                },
                "required": ["ticket_id", "national_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": (
                "Real-time web search for Iranian cities, attractions, weather, "
                "travel conditions. NEVER for ticket prices, availability, or "
                "company policies."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Search query."},
                    "max_results": {
                        "type": "integer",
                        "description": "Max results, 1–10. Default 5.",
                    },
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_company_knowledge",
            "description": (
                "Search company FAQ, refund policy, and booking procedures (RAG). "
                "Use for questions about how the company works."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "top_k": {
                        "type": "integer",
                        "description": "Number of chunks to return. Default 4.",
                    },
                },
                "required": ["query"],
            },
        },
    },
]


# ─────────────────────────────────────────────
# Session store
# ─────────────────────────────────────────────

SESSIONS: dict[str, SessionState] = {}


def get_session(session_id: str) -> SessionState:
    if session_id not in SESSIONS:
        SESSIONS[session_id] = SessionState(session_id=session_id)
        logger.info("New session created: %s", session_id)
    return SESSIONS[session_id]


def reset_session(session_id: str) -> None:
    SESSIONS.pop(session_id, None)
    logger.info("Session reset: %s", session_id)


# ─────────────────────────────────────────────
# LLM client (lazy)
# ─────────────────────────────────────────────

_client = None


def _get_client():
    """Return the LLM client (Groq by default; OpenAI-compatible if configured)."""
    global _client
    if _client is not None:
        return _client

    if settings.LLM_BASE_URL:
        from openai import OpenAI
        logger.info("Using OpenAI-compatible client at %s", settings.LLM_BASE_URL)
        _client = OpenAI(
            api_key=settings.GROQ_API_KEY or "not-needed",
            base_url=settings.LLM_BASE_URL,
        )
    else:
        from groq import Groq
        logger.info("Using Groq client, model=%s", settings.GROQ_MODEL)
        _client = Groq(api_key=settings.GROQ_API_KEY)
    return _client


def _call_llm(messages: list[dict]):
    """Send messages to the LLM with tool schemas. Returns the raw response."""
    client = _get_client()
    return client.chat.completions.create(
        model=settings.GROQ_MODEL,
        messages=messages,
        tools=TOOL_SCHEMAS,
        tool_choice="auto",
        temperature=LLM_TEMPERATURE,
        max_tokens=LLM_MAX_TOKENS,
    )


# ─────────────────────────────────────────────
# Message construction
# ─────────────────────────────────────────────

def _build_messages(session: SessionState) -> list[dict]:
    """System prompt (with today's date) + truncated history."""
    messages: list[dict] = [
        {"role": "system", "content": build_system_prompt(today_iso())}
    ]

    history = session.history[-MAX_HISTORY_MESSAGES:]
    # Never start with an assistant message (API convention)
    while history and history[0].get("role") == "assistant":
        history = history[1:]

    messages.extend(history)
    return messages


def _assistant_tool_call_message(msg) -> dict:
    """Convert an LLM assistant message with tool_calls into a dict."""
    return {
        "role": "assistant",
        "content": None if msg.tool_calls else (msg.content or ""),
        "tool_calls": [
            {
                "id": tc.id,
                "type": "function",
                "function": {
                    "name": tc.function.name,
                    "arguments": tc.function.arguments,
                },
            }
            for tc in msg.tool_calls
        ],
    }


# ─────────────────────────────────────────────
# Tool execution
# ─────────────────────────────────────────────

def _execute_tool(name: str, args: dict) -> dict:
    """Run a tool and return its result dict. Never raises."""
    if name not in TOOL_DISPATCH:
        logger.warning("Unknown tool: %s", name)
        return {
            "status": "error",
            "error_code": "UNKNOWN_TOOL",
            "message": f"ابزار ناشناخته: {name}",
        }
    try:
        return TOOL_DISPATCH[name](**args)
    except TypeError as exc:
        logger.warning("Bad tool args for %s: %s", name, exc)
        return {
            "status": "error",
            "error_code": "BAD_ARGS",
            "message": f"پارامترهای نامعتبر: {exc}",
        }
    except NotImplementedError:
        logger.warning("Tool not implemented: %s", name)
        return {
            "status": "error",
            "error_code": "NOT_IMPLEMENTED",
            "message": "این سرویس فعلاً در دسترس نیست. لطفاً بعداً تلاش کنید.",
        }
    except Exception:
        logger.exception("Tool execution failed: %s", name)
        return {
            "status": "error",
            "error_code": "TOOL_ERROR",
            "message": "خطای داخلی در اجرای سرویس.",
        }

def _summarize_tool_result(result: dict) -> str:
    """One-line summary of a tool result for UI display."""
    status = result.get("status", "?")
    source = result.get("source", "?")
    if status == "success":
        data = result.get("data") or {}
        if source == "ticket_api":
            if "ticket" in data:
                return f"OK · ticket {data['ticket'].get('ticket_id', '')}"
            if "refund_amount" in data:
                return f"OK · refund {data['refund_amount']:,} T"
            return "OK"
        if source == "rag":
            n = len(data.get("results") or [])
            return f"OK · {n} chunks"
        if source == "web_search":
            n = len(data.get("results") or [])
            return f"OK · {n} results"
        return "OK"
    return f"ERROR · {result.get('error_code', 'unknown')}"


async def _run_tool(name: str, args: dict, step_factory) -> dict:
    """Execute a tool, optionally wrapping it in a UI step context manager."""
    if step_factory is None:
        return _execute_tool(name, args)

    async with step_factory(name, args) as step:
        result = _execute_tool(name, args)
        if step is not None:
            try:
                step.output = _summarize_tool_result(result)
            except Exception:
                logger.debug("Could not set step.output", exc_info=True)
        return result


# ─────────────────────────────────────────────
# Agent loop
# ─────────────────────────────────────────────

async def handle_message(
    session_id: str,
    user_message: str,
    step_factory=None,
) -> str:
    session = get_session(session_id)
    session.history.append({"role": "user", "content": user_message})

    messages = _build_messages(session)
    tool_calls_this_turn = 0
    final_text = ""

    try:
        while tool_calls_this_turn < MAX_TOOL_CALLS:
            response = _call_llm(messages)
            msg = response.choices[0].message

            if not msg.tool_calls:
                final_text = (msg.content or "").strip()
                break

            messages.append(_assistant_tool_call_message(msg))

            for tc in msg.tool_calls:
                tool_calls_this_turn += 1
                name = tc.function.name

                try:
                    args = json.loads(tc.function.arguments or "{}")
                except json.JSONDecodeError:
                    logger.warning("Invalid JSON in tool args: %s", tc.function.arguments)
                    args = {}
                result = await _run_tool(name, args, step_factory)
                logger.info(
                    "Tool call: %s | status=%s | turn_count=%d",
                    name, result.get("status"), tool_calls_this_turn,
                )

                messages.append({
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": json.dumps(result, ensure_ascii=False),
                })

                if tool_calls_this_turn >= MAX_TOOL_CALLS:
                    break
        else:
            # Loop guard hit
            logger.warning("Tool-call limit reached for session %s", session_id)
            final_text = (
                "متأسفانه نتوانستم درخواست شما را در تعداد مراحل مجاز کامل کنم. "
                "لطفاً درخواست را دقیق‌تر بیان کنید یا اطلاعات را مرحله‌به‌مرحله وارد کنید."
            )

    except Exception:
        logger.exception("Agent loop failed for session %s", session_id)
        final_text = (
            "⚠️ متأسفانه در پردازش درخواست خطایی رخ داد. "
            "لطفاً دوباره تلاش کنید."
        )

    if not final_text:
        final_text = "متأسفانه پاسخی دریافت نشد. لطفاً دوباره تلاش کنید."

    session.history.append({"role": "assistant", "content": final_text})
    session.tool_call_count = tool_calls_this_turn

    logger.info(
        "Turn complete | session=%s | tools=%d | reply_len=%d",
        session_id, tool_calls_this_turn, len(final_text),
    )
    return final_text
