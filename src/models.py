"""Dataclasses for domain models."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Any, Literal, Optional


# ─────────────────────────────────────────────
# Domain
# ─────────────────────────────────────────────

@dataclass
class Passenger:
    full_name: str
    national_id: str              # 10 digits
    phone: str                    # 11 digits, starts with 09
    preferences: Optional[str] = None


@dataclass
class Ticket:
    ticket_id: str                # TRV-YYYYMMDD-XXXX
    origin: str
    destination: str
    travel_date: str              # YYYY-MM-DD
    departure_time: str           # HH:MM
    arrival_time: str             # HH:MM
    passenger: Passenger
    price: int                    # Toman
    status: Literal["confirmed", "cancelled", "completed"] = "confirmed"
    created_at: str = field(default_factory=lambda: datetime.utcnow().isoformat())
    cancelled_at: Optional[str] = None
    refund_amount: Optional[int] = None

    def to_dict(self, mask: bool = False) -> dict[str, Any]:
        """Serialize. If mask=True, sensitive fields are masked."""
        data = asdict(self)
        if mask:
            # local import to avoid circular dependency
            from src.utils import mask_national_id, mask_phone
            data["passenger"]["national_id"] = mask_national_id(self.passenger.national_id)
            data["passenger"]["phone"] = mask_phone(self.passenger.phone)
        return data


# ─────────────────────────────────────────────
# Session
# ─────────────────────────────────────────────

@dataclass
class SessionState:
    session_id: str
    language: str = "fa"                              # "fa" | "en"
    history: list[dict[str, Any]] = field(default_factory=list)
    slots: dict[str, Any] = field(default_factory=dict)
    last_tool_result: Optional[dict[str, Any]] = None
    created_at: str = field(default_factory=lambda: datetime.utcnow().isoformat())
    tool_call_count: int = 0                          # guard against infinite loops


# ─────────────────────────────────────────────
# Tool result envelope
# ─────────────────────────────────────────────

@dataclass
class ToolResult:
    status: Literal["success", "error"]
    source: Literal["ticket_api", "rag", "web_search"]
    data: Optional[dict[str, Any]] = None
    error_code: Optional[str] = None
    message: Optional[str] = None
    hint: Optional[str] = None
    timestamp: str = field(default_factory=lambda: datetime.utcnow().isoformat())

    def to_dict(self) -> dict[str, Any]:
        return {k: v for k, v in asdict(self).items() if v is not None}