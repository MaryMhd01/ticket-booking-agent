"""Ticket Management tools — Step 3 complete implementation.

Implements the simulated Ticket API with:
  - Route-based pricing + seasonal multipliers
  - Refund calculation per policy (90 / 50 / 0)
  - Field validation
  - Capacity check (50 seats per route per day)
  - Ticket ID generation (TRV-YYYYMMDD-XXXX)
  - PII masking on all reads
"""
from __future__ import annotations

import zlib
from datetime import datetime

from src.logging_config import get_logger
from src.models import Passenger, Ticket, ToolResult
from src.utils import (
    is_future_date,
    is_valid_iso_date,
    is_valid_national_id,
    is_valid_phone,
    now_tehran,
    parse_iso_date,
    to_jalali_str,
)

logger = get_logger(__name__)

# ─────────────────────────────────────────────
# Constants
# ─────────────────────────────────────────────

SUPPORTED_CITIES = {
    "tehran", "mashhad", "isfahan", "shiraz", "tabriz",
    "kish", "yazd", "rasht", "ahvaz", "kerman",
}

CITY_ALIASES = {
    "تهران": "tehran",
    "مشهد": "mashhad",
    "اصفهان": "isfahan",
    "شیراز": "shiraz",
    "تبریز": "tabriz",
    "کیش": "kish",
    "یزد": "yazd",
    "رشت": "rasht",
    "اهواز": "ahvaz",
    "کرمان": "kerman",
    "esfahan": "isfahan",  # common English variant
}

BASE_PRICES = {
    frozenset(("tehran", "mashhad")): 2_500_000,
    frozenset(("tehran", "shiraz")): 2_200_000,
    frozenset(("tehran", "isfahan")): 1_800_000,
    frozenset(("tehran", "tabriz")): 2_000_000,
    frozenset(("tehran", "kish")): 3_500_000,
}
DEFAULT_PRICE = 1_500_000

CAPACITY_PER_ROUTE_PER_DAY = 50

# In-memory store
TICKETS: dict[str, Ticket] = {}
_DAILY_COUNTER: dict[str, int] = {}  # date_str → count


# ─────────────────────────────────────────────
# Helpers — city / price / refund / capacity
# ─────────────────────────────────────────────

def _canonical_city(name: str) -> str | None:
    """Return canonical English city name or None if unsupported."""
    if not name:
        return None
    name = name.strip()
    lower = name.lower()
    if lower in SUPPORTED_CITIES:
        return lower
    if name in CITY_ALIASES:       # Persian exact
        return CITY_ALIASES[name]
    if lower in CITY_ALIASES:      # English alias
        return CITY_ALIASES[lower]
    return None


def _seasonal_multiplier(d) -> float:
    """Nowruz (Mar 20 – Apr 5) and summer (Jun–Aug): 1.20."""
    if (d.month == 3 and d.day >= 20) or (d.month == 4 and d.day <= 5):
        return 1.20
    if 6 <= d.month <= 8:
        return 1.20
    return 1.00


def calculate_price(origin: str, destination: str, travel_date_iso: str) -> int:
    """Compute the final price in Toman."""
    base = BASE_PRICES.get(frozenset((origin, destination)), DEFAULT_PRICE)
    travel_date = parse_iso_date(travel_date_iso)
    return int(round(base * _seasonal_multiplier(travel_date)))


def calculate_refund(
    price: int,
    travel_date_iso: str,
    departure_time: str = "00:00",
    now: datetime | None = None,
) -> dict:
    """Compute refund per policy.

    Returns dict with: refund_rate, refund_amount, penalty,
    hours_remaining, reason.
    """
    if now is None:
        now = now_tehran()
    travel_dt = datetime.fromisoformat(
        f"{travel_date_iso}T{departure_time}:00"
    ).replace(tzinfo=now.tzinfo)
    delta_hours = (travel_dt - now).total_seconds() / 3600.0

    if delta_hours < 0:
        return {
            "refund_rate": 0.0,
            "refund_amount": 0,
            "penalty": price,
            "hours_remaining": round(delta_hours, 2),
            "reason": "travel_date_passed",
        }
    if delta_hours >= 48:
        rate = 0.90
    elif delta_hours >= 24:
        rate = 0.50
    else:
        rate = 0.0

    refund = int(round(price * rate))
    return {
        "refund_rate": rate,
        "refund_amount": refund,
        "penalty": price - refund,
        "hours_remaining": round(delta_hours, 2),
        "reason": "ok",
    }


def _simulate_times(origin: str, destination: str) -> tuple[str, str]:
    """Deterministic departure/arrival times per route."""
    seed = zlib.crc32(f"{origin}-{destination}".encode("utf-8")) & 0xFFFF
    dep_h = seed % 12 + 6              # 06:00 – 17:00
    duration = 2 + (seed % 6)          # 2–7 hours
    arr_h = (dep_h + duration) % 24
    return f"{dep_h:02d}:00", f"{arr_h:02d}:30"


def _generate_ticket_id(now: datetime | None = None) -> str:
    """Generate TRV-YYYYMMDD-XXXX (counter resets daily)."""
    if now is None:
        now = now_tehran()
    date_str = now.strftime("%Y%m%d")
    count = _DAILY_COUNTER.get(date_str, 0) + 1
    _DAILY_COUNTER[date_str] = count
    return f"TRV-{date_str}-{count:04d}"


def _count_bookings_on_route(origin: str, destination: str, travel_date: str) -> int:
    key = frozenset((origin, destination))
    return sum(
        1 for t in TICKETS.values()
        if t.status == "confirmed"
        and frozenset((t.origin, t.destination)) == key
        and t.travel_date == travel_date
    )


def _enrich_for_display(ticket: Ticket) -> dict:
    """Ticket dict with masked PII + Jalali date for display."""
    data = ticket.to_dict(mask=True)
    try:
        data["travel_date_jalali"] = to_jalali_str(parse_iso_date(ticket.travel_date))
    except Exception:
        pass
    return data


# ─────────────────────────────────────────────
# Response helpers
# ─────────────────────────────────────────────

def _ok(data: dict, message: str | None = None) -> dict:
    return ToolResult(
        status="success", source="ticket_api", data=data, message=message,
    ).to_dict()


def _err(code: str, message: str, hint: str | None = None) -> dict:
    return ToolResult(
        status="error",
        source="ticket_api",
        error_code=code,
        message=message,
        hint=hint,
    ).to_dict()


# ─────────────────────────────────────────────
# Validation
# ─────────────────────────────────────────────

def _validate_booking_inputs(
    origin: str,
    destination: str,
    travel_date: str,
    full_name: str,
    national_id: str,
    phone: str,
) -> tuple[dict | None, dict | None]:
    """Return (cleaned_dict, error_response). Exactly one is None."""
    o = _canonical_city(origin)
    if not o:
        return None, _err(
            "INVALID_ORIGIN",
            f"شهر مبدأ «{origin}» پشتیبانی نمی‌شود.",
            "شهرهای مجاز: تهران، مشهد، اصفهان، شیراز، تبریز، کیش، یزد، رشت، اهواز، کرمان.",
        )

    d = _canonical_city(destination)
    if not d:
        return None, _err(
            "INVALID_DESTINATION",
            f"شهر مقصد «{destination}» پشتیبانی نمی‌شود.",
            "شهرهای مجاز: تهران، مشهد، اصفهان، شیراز، تبریز، کیش، یزد، رشت، اهواز، کرمان.",
        )

    if o == d:
        return None, _err("SAME_CITY", "مبدأ و مقصد نباید یکسان باشند.")

    if not is_valid_iso_date(travel_date):
        return None, _err(
            "INVALID_DATE_FORMAT",
            "تاریخ سفر باید به فرمت YYYY-MM-DD باشد.",
            "مثال: 2025-03-20",
        )

    if not is_future_date(travel_date):
        return None, _err(
            "PAST_DATE",
            "تاریخ سفر نمی‌تواند در گذشته باشد.",
            "تاریخ امروز یا بعد از آن را وارد کنید.",
        )

    if not full_name or len(full_name.strip()) < 3:
        return None, _err(
            "INVALID_NAME",
            "نام مسافر باید حداقل ۳ کاراکتر باشد.",
        )

    if not is_valid_national_id(national_id):
        return None, _err(
            "INVALID_NATIONAL_ID",
            "کد ملی باید دقیقاً ۱۰ رقم باشد.",
        )

    if not is_valid_phone(phone):
        return None, _err(
            "INVALID_PHONE",
            "شماره موبایل باید ۱۱ رقم و با ۰۹ شروع شود.",
        )

    return {
        "origin": o,
        "destination": d,
        "travel_date": travel_date,
        "full_name": full_name.strip(),
        "national_id": national_id.strip(),
        "phone": phone.strip(),
    }, None


# ─────────────────────────────────────────────
# Public tools
# ─────────────────────────────────────────────

def book_ticket(
    *,
    origin: str,
    destination: str,
    travel_date: str,
    full_name: str,
    national_id: str,
    phone: str,
    preferences: str | None = None,
) -> dict:
    """Book a domestic Iranian ticket. Returns ToolResult.to_dict()."""
    cleaned, err = _validate_booking_inputs(
        origin, destination, travel_date, full_name, national_id, phone
    )
    if err:
        return err

    booked = _count_bookings_on_route(
        cleaned["origin"], cleaned["destination"], cleaned["travel_date"]
    )
    if booked >= CAPACITY_PER_ROUTE_PER_DAY:
        return _err(
            "CAPACITY_FULL",
            "ظرفیت این مسیر در این تاریخ تکمیل است.",
            "لطفاً تاریخ دیگری را امتحان کنید.",
        )

    price = calculate_price(
        cleaned["origin"], cleaned["destination"], cleaned["travel_date"]
    )
    dep_time, arr_time = _simulate_times(cleaned["origin"], cleaned["destination"])
    ticket_id = _generate_ticket_id()

    passenger = Passenger(
        full_name=cleaned["full_name"],
        national_id=cleaned["national_id"],
        phone=cleaned["phone"],
        preferences=preferences,
    )
    ticket = Ticket(
        ticket_id=ticket_id,
        origin=cleaned["origin"],
        destination=cleaned["destination"],
        travel_date=cleaned["travel_date"],
        departure_time=dep_time,
        arrival_time=arr_time,
        passenger=passenger,
        price=price,
    )
    TICKETS[ticket_id] = ticket
    logger.info("Ticket booked: %s | %s→%s | %s | %d",
                ticket_id, ticket.origin, ticket.destination,
                ticket.travel_date, ticket.price)

    return _ok(
        {"ticket": _enrich_for_display(ticket)},
        message=f"بلیت با کد {ticket_id} صادر شد.",
    )


def cancel_ticket(*, ticket_id: str, national_id: str) -> dict:
    """Cancel a ticket and compute refund per policy."""
    if not ticket_id or ticket_id not in TICKETS:
        return _err("TICKET_NOT_FOUND", "بلیتی با این کد یافت نشد.")

    ticket = TICKETS[ticket_id]

    if ticket.passenger.national_id != (national_id or "").strip():
        return _err("NATIONAL_ID_MISMATCH", "کد ملی با بلیت مطابقت ندارد.")

    if ticket.status == "cancelled":
        return _err("ALREADY_CANCELLED", "این بلیت قبلاً لغو شده است.")

    refund = calculate_refund(ticket.price, ticket.travel_date, ticket.departure_time)
    if refund["reason"] == "travel_date_passed":
        return _err(
            "TRAVEL_DATE_PASSED",
            "تاریخ سفر گذشته؛ لغو امکان‌پذیر نیست.",
        )

    ticket.status = "cancelled"
    ticket.cancelled_at = now_tehran().isoformat()
    ticket.refund_amount = refund["refund_amount"]

    logger.info("Ticket cancelled: %s | refund=%d | rate=%.2f",
                ticket_id, refund["refund_amount"], refund["refund_rate"])

    return _ok(
        {
            "ticket_id": ticket.ticket_id,
            "origin": ticket.origin,
            "destination": ticket.destination,
            "travel_date": ticket.travel_date,
            "original_price": ticket.price,
            "refund_rate": refund["refund_rate"],
            "refund_amount": refund["refund_amount"],
            "penalty": refund["penalty"],
            "new_status": ticket.status,
            "cancelled_at": ticket.cancelled_at,
        },
        message=f"بلیت لغو شد. مبلغ استرداد: {refund['refund_amount']:,} تومان",
    )


def get_ticket_info(*, ticket_id: str, national_id: str) -> dict:
    """Retrieve ticket details (with masked PII)."""
    if not ticket_id or ticket_id not in TICKETS:
        return _err("TICKET_NOT_FOUND", "بلیتی با این کد یافت نشد.")

    ticket = TICKETS[ticket_id]
    if ticket.passenger.national_id != (national_id or "").strip():
        return _err("NATIONAL_ID_MISMATCH", "کد ملی با بلیت مطابقت ندارد.")

    return _ok({"ticket": _enrich_for_display(ticket)})


# ─────────────────────────────────────────────
# Web Search — Step 5 (stub)
# ─────────────────────────────────────────────

def web_search(*, query: str, max_results: int = 5) -> dict:
    """Search the web via Tavily.

    Rules:
      - Never use for ticket prices or availability.
      - Never use for company policies (use search_company_knowledge).
      - Handle missing API key, rate limits (429), and timeouts gracefully.
    """
    import time

    from src.config import settings

    query = (query or "").strip()
    if not query:
        return ToolResult(
            status="error",
            source="web_search",
            error_code="EMPTY_QUERY",
            message="عبارت جستجو خالی است.",
        ).to_dict()

    if not settings.TAVILY_API_KEY:
        return ToolResult(
            status="error",
            source="web_search",
            error_code="MISSING_API_KEY",
            message="کلید Tavily تنظیم نشده است.",
            hint="TAVILY_API_KEY را در فایل .env قرار دهید.",
        ).to_dict()

    max_results = max(1, min(int(max_results or 5), 10))

    try:
        from tavily import TavilyClient
    except ImportError:
        return ToolResult(
            status="error",
            source="web_search",
            error_code="MISSING_DEPENDENCY",
            message="کتابخانه tavily-python نصب نیست.",
            hint="pip install tavily-python",
        ).to_dict()

    client = TavilyClient(api_key=settings.TAVILY_API_KEY)

    last_exc: Exception | None = None
    for attempt in range(2):  # 1 retry
        try:
            response = client.search(
                query=query,
                max_results=max_results,
                search_depth="basic",
                include_answer=False,
                include_raw_content=False,
            )
            results = [
                {
                    "title": r.get("title", ""),
                    "url": r.get("url", ""),
                    "content": r.get("content", ""),
                    "score": r.get("score"),
                }
                for r in (response.get("results") or [])
            ]

            if not results:
                return ToolResult(
                    status="success",
                    source="web_search",
                    data={"results": [], "query": query},
                    message="نتیجه‌ای برای این جستجو یافت نشد.",
                ).to_dict()

            logger.info("web_search: %d results for %r", len(results), query)
            return ToolResult(
                status="success",
                source="web_search",
                data={"results": results, "query": query},
            ).to_dict()

        except Exception as exc:
            last_exc = exc
            msg = str(exc).lower()
            is_rate_limit = "429" in msg or "rate limit" in msg
            is_timeout = "timeout" in msg or "timed out" in msg

            if is_rate_limit and attempt == 0:
                time.sleep(1.5)
                continue
            if is_timeout and attempt == 0:
                continue
            break

    logger.warning("web_search failed: %s", last_exc)
    msg = str(last_exc).lower() if last_exc else ""
    if "429" in msg or "rate limit" in msg:
        code, message = "RATE_LIMITED", "سرویس جستجو موقتاً محدود شده است."
    elif "timeout" in msg or "timed out" in msg:
        code, message = "TIMEOUT", "درخواست جستجو زمان‌بر شد."
    else:
        code, message = "SEARCH_FAILED", "جستجوی وب با خطا مواجه شد."

    return ToolResult(
        status="error",
        source="web_search",
        error_code=code,
        message=message,
        hint="لطفاً چند لحظه بعد دوباره تلاش کنید.",
    ).to_dict()


# ─────────────────────────────────────────────
# RAG — Step 4 (stub)
# ─────────────────────────────────────────────

def search_company_knowledge(*, query: str, top_k: int = 4) -> dict:
    """Retrieve from company knowledge base (ChromaDB RAG)."""
    from src.rag import get_rag

    try:
        rag = get_rag()
        if rag.is_empty():
            logger.info("RAG collection empty; indexing data/ ...")
            rag.index_data_dir()

        hits = rag.search(query, top_k=top_k)
        if not hits:
            return ToolResult(
                status="success",
                source="rag",
                data={"results": []},
                message="نتیجه‌ای در پایگاه دانش یافت نشد.",
            ).to_dict()

        return ToolResult(
            status="success",
            source="rag",
            data={"results": hits, "query": query},
        ).to_dict()
    except Exception as exc:
        logger.exception("RAG search failed")
        return ToolResult(
            status="error",
            source="rag",
            error_code="RAG_ERROR",
            message=f"جستجو در پایگاه دانش با خطا مواجه شد: {exc}",
            hint="لطفاً دوباره تلاش کنید یا با پشتیبانی تماس بگیرید.",
        ).to_dict()


# ─────────────────────────────────────────────
# Dispatch table (used by manager in Step 6)
# ─────────────────────────────────────────────

TOOL_DISPATCH = {
    "book_ticket": book_ticket,
    "cancel_ticket": cancel_ticket,
    "get_ticket_info": get_ticket_info,
    "web_search": web_search,
    "search_company_knowledge": search_company_knowledge,
}