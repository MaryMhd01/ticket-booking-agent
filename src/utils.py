"""Shared utilities: masking, dates, validation."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import jdatetime

from src.config import settings


# ─────────────────────────────────────────────
# Masking (PII)
# ─────────────────────────────────────────────

def mask_national_id(nid: str) -> str:
    """Mask a 10-digit national ID, keeping the last 2 digits."""
    nid = (nid or "").strip()
    if len(nid) != 10:
        return "*" * len(nid)
    return f"{'*' * 8}{nid[-2:]}"


def mask_phone(phone: str) -> str:
    """Mask a phone number, keeping first 3 and last 3 digits."""
    phone = (phone or "").strip()
    if len(phone) < 6:
        return "*" * len(phone)
    return f"{phone[:3]}{'*' * (len(phone) - 6)}{phone[-3:]}"


# ─────────────────────────────────────────────
# Dates
# ─────────────────────────────────────────────

def now_tehran() -> datetime:
    return datetime.now(ZoneInfo(settings.APP_TIMEZONE))


def today_tehran() -> date:
    return now_tehran().date()


def today_iso() -> str:
    return today_tehran().isoformat()


def parse_iso_date(s: str) -> date:
    return datetime.strptime(s, "%Y-%m-%d").date()


def to_jalali_str(d: date) -> str:
    j = jdatetime.date.fromgregorian(date=d)
    return j.strftime("%Y/%m/%d")


def from_jalali_str(s: str) -> date:
    """Parse 'YYYY/MM/DD' Jalali to Gregorian date."""
    j = jdatetime.datetime.strptime(s, "%Y/%m/%d").date()
    return j.togregorian()


def human_relative_date(text: str) -> date | None:
    """Best-effort parser for Persian/English relative dates.

    Handles: امروز، فردا، پس‌فردا، دیروز، شنبه آینده، یکشنبه آینده ...
    Returns None if not recognized (agent will ask for clarification).
    """
    text = text.strip().replace("\u200c", "")  # remove ZWNJ
    today = today_tehran()

    simple = {
        "امروز": today,
        "today": today,
        "فردا": today + timedelta(days=1),
        "tomorrow": today + timedelta(days=1),
        "پس فردا": today + timedelta(days=2),
        "پسفردا": today + timedelta(days=2),
        "دیروز": today - timedelta(days=1),
        "yesterday": today - timedelta(days=1),
    }
    if text in simple:
        return simple[text]

    # Jalali weekday names → 0=Sat .. 6=Fri
    weekday_map = {
        "شنبه": 0,
        "یکشنبه": 1,
        "دوشنبه": 2,
        "سه شنبه": 3,
        "سهشنبه": 3,
        "چهارشنبه": 4,
        "پنجشنبه": 5,
        "پنج شنبه": 5,
        "جمعه": 6,
    }
    if "آینده" in text or "بعد" in text:
        for name, target_wd in weekday_map.items():
            if name in text:
                jalali_today = jdatetime.date.fromgregorian(date=today)
                jalali_wd = jalali_today.weekday()  # Sat=0..Fri=6
                delta = (target_wd - jalali_wd) % 7
                if delta == 0:
                    delta = 7
                return today + timedelta(days=delta)

    return None


# ─────────────────────────────────────────────
# Validation
# ─────────────────────────────────────────────

_NID_RE = re.compile(r"^\d{10}$")
_PHONE_RE = re.compile(r"^09\d{9}$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def is_valid_national_id(nid: str) -> bool:
    return bool(_NID_RE.match((nid or "").strip()))


def is_valid_phone(phone: str) -> bool:
    return bool(_PHONE_RE.match((phone or "").strip()))


def is_valid_iso_date(s: str) -> bool:
    if not _DATE_RE.match((s or "").strip()):
        return False
    try:
        parse_iso_date(s)
        return True
    except ValueError:
        return False


def is_future_date(s: str) -> bool:
    try:
        return parse_iso_date(s) >= today_tehran()
    except ValueError:
        return False