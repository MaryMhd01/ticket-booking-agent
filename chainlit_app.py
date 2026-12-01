"""Chainlit entrypoint — Step 8 complete UI."""
from __future__ import annotations

import chainlit as cl

from src.config import settings
from src.logging_config import setup_logging, get_logger
from src.manager import get_session, handle_message, reset_session

setup_logging()
logger = get_logger(__name__)


WELCOME_FA_EN = """\
# سلام 👋
به **پشتیبانی سفر داخلی** خوش آمدید.

می‌توانم در این موارد کمکتان کنم:
- 🎫 **رزرو بلیت** — بگویید مبدأ، مقصد، تاریخ، نام، کد ملی، شماره موبایل
- ❌ **لغو بلیت** — کد بلیت و کد ملی را بدهید
- 🔍 **استعلام بلیت** — کد بلیت و کد ملی را بدهید
- 🧭 **پیشنهاد مقصد** — بگویید چه سبکی از سفر را دوست دارید

---

# Hi 👋
Welcome to **Domestic Travel Support**.

I can help you with:
- 🎫 **Book a ticket** — tell me origin, destination, date, name, national ID, phone
- ❌ **Cancel a ticket** — provide ticket ID and national ID
- 🔍 **Look up a ticket** — provide ticket ID and national ID
- 🧭 **Suggest destinations** — tell me your travel preferences

💬 پاسخ به زبان پیام شما داده می‌شود. / I reply in your language.
"""


def _reset_button() -> list[cl.Action]:
    return [
        cl.Action(
            name="reset_session",
            value="reset",
            label="🔄 شروع دوباره / Start over",
        )
    ]


# ─────────────────────────────────────────────
# Lifecycle
# ─────────────────────────────────────────────

@cl.on_chat_start
async def on_chat_start() -> None:
    session_id = cl.context.session.id
    cl.user_session.set("session_id", session_id)
    get_session(session_id)

    logger.info("Chat started | session=%s", session_id)

    missing = settings.missing_keys()
    if missing:
        logger.warning("Missing keys: %s", ", ".join(missing))
        warn = (
            "\n\n---\n"
            "⚠️ **توجه:** کلیدهای زیر تنظیم نشده‌اند و برخی سرویس‌ها کار نمی‌کنند:\n"
            + "\n".join(f"- `{m}`" for m in missing)
        )
    else:
        warn = ""

    await cl.Message(
        content=WELCOME_FA_EN + warn,
        author="Assistant",
        actions=_reset_button(),
    ).send()


@cl.action_callback("reset_session")
async def on_reset(action: cl.Action) -> None:
    session_id = cl.user_session.get("session_id") or cl.context.session.id
    reset_session(session_id)
    get_session(session_id)
    await cl.Message(
        content="🔄 جلسه بازنشانی شد. از نو شروع کنیم. / Session reset. Let's start fresh.",
        author="Assistant",
    ).send()
    await action.remove()


# ─────────────────────────────────────────────
# Message handling
# ─────────────────────────────────────────────

def _step_factory(name: str, args: dict):
    """Return a Chainlit step context manager for a tool call."""
    return cl.Step(name=name, type="tool")


@cl.on_message
async def on_message(message: cl.Message) -> None:
    session_id = cl.user_session.get("session_id") or cl.context.session.id

    # ── File uploads (receipt only; OCR is out of scope) ──
    files = []
    for el in (message.elements or []):
        if getattr(el, "type", None) == "file":
            files.append(getattr(el, "name", "file"))
    if files:
        session = get_session(session_id)
        session.slots.setdefault("uploaded_files", []).extend(files)
        logger.info("Files uploaded | session=%s | files=%s", session_id, files)

    user_text = (message.content or "").strip()
    if files and not user_text:
        user_text = f"[کاربر فایل(ها) را آپلود کرد: {', '.join(files)}]"

    logger.info("User message | session=%s | len=%d", session_id, len(user_text))

    try:
        reply = await handle_message(
            session_id, user_text, step_factory=_step_factory
        )
    except Exception as exc:
        logger.exception("handle_message failed")
        reply = (
            "⚠️ متأسفانه خطایی رخ داد. لطفاً دوباره تلاش کنید.\n"
            "Sorry, something went wrong. Please try again.\n"
            f"(`{type(exc).__name__}`)"
        )

    await cl.Message(content=reply, author="Assistant").send()