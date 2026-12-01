"""Unit tests for src/tools.py — Step 3.

Run with:
    python -m unittest tests.test_tools -v
"""
from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone

from src.tools import (
    CAPACITY_PER_ROUTE_PER_DAY,
    TICKETS,
    _DAILY_COUNTER,
    book_ticket,
    calculate_price,
    calculate_refund,
    cancel_ticket,
    get_ticket_info,
)
from src.utils import today_tehran


def _future_iso(days_ahead: int) -> str:
    return (today_tehran() + timedelta(days=days_ahead)).isoformat()


def _reset():
    TICKETS.clear()
    _DAILY_COUNTER.clear()


# ─────────────────────────────────────────────
# Pricing
# ─────────────────────────────────────────────

class TestPricing(unittest.TestCase):
    def test_base_price_tehran_mashhad(self):
        # pick a neutral month (not Nowruz, not summer)
        for delta in range(30, 400):
            d = today_tehran() + timedelta(days=delta)
            if d.month in (1, 2, 5, 9, 10, 11, 12):
                self.assertEqual(
                    calculate_price("tehran", "mashhad", d.isoformat()),
                    2_500_000,
                )
                return
        self.skipTest("Could not find a neutral month within range")

    def test_summer_multiplier(self):
        # find a future date in June-August
        for delta in range(30, 400):
            d = today_tehran() + timedelta(days=delta)
            if 6 <= d.month <= 8:
                expected = int(round(2_500_000 * 1.20))
                self.assertEqual(
                    calculate_price("tehran", "mashhad", d.isoformat()),
                    expected,
                )
                return
        self.skipTest("Could not find a summer month within range")

    def test_default_price_for_unknown_route(self):
        for delta in range(30, 400):
            d = today_tehran() + timedelta(days=delta)
            if d.month in (1, 2, 5, 9, 10, 11, 12):
                self.assertEqual(
                    calculate_price("yazd", "rasht", d.isoformat()),
                    1_500_000,
                )
                return


# ─────────────────────────────────────────────
# Refund calculation (unit-level, deterministic)
# ─────────────────────────────────────────────

class TestRefundMath(unittest.TestCase):
    def setUp(self):
        # 2025-11-01 12:00 UTC — fixed reference point
        self.now = datetime(2025, 11, 1, 12, 0, 0, tzinfo=timezone.utc)

    def test_90_percent_tier(self):
        # departure 72 hours ahead
        r = calculate_refund(1_000_000, "2025-11-04", "12:00", now=self.now)
        self.assertEqual(r["refund_rate"], 0.90)
        self.assertEqual(r["refund_amount"], 900_000)
        self.assertEqual(r["penalty"], 100_000)

    def test_50_percent_tier(self):
        # departure 36 hours ahead
        r = calculate_refund(1_000_000, "2025-11-03", "00:00", now=self.now)
        self.assertEqual(r["refund_rate"], 0.50)
        self.assertEqual(r["refund_amount"], 500_000)

    def test_0_percent_tier(self):
        # departure 12 hours ahead
        r = calculate_refund(1_000_000, "2025-11-02", "00:00", now=self.now)
        self.assertEqual(r["refund_rate"], 0.0)
        self.assertEqual(r["refund_amount"], 0)

    def test_past_departure(self):
        r = calculate_refund(1_000_000, "2025-10-31", "00:00", now=self.now)
        self.assertEqual(r["reason"], "travel_date_passed")

    def test_boundary_48_hours(self):
        # exactly 48 hours → 90%
        r = calculate_refund(1_000_000, "2025-11-03", "12:00", now=self.now)
        self.assertEqual(r["refund_rate"], 0.90)

    def test_boundary_24_hours(self):
        # exactly 24 hours → 50%
        r = calculate_refund(1_000_000, "2025-11-02", "12:00", now=self.now)
        self.assertEqual(r["refund_rate"], 0.50)


# ─────────────────────────────────────────────
# Booking
# ─────────────────────────────────────────────

class TestBooking(unittest.TestCase):
    def setUp(self):
        _reset()

    def test_successful_booking(self):
        r = book_ticket(
            origin="تهران",
            destination="مشهد",
            travel_date=_future_iso(30),
            full_name="علی رضایی",
            national_id="0012345678",
            phone="09123456789",
        )
        self.assertEqual(r["status"], "success")
        self.assertIn("ticket", r["data"])
        tid = r["data"]["ticket"]["ticket_id"]
        self.assertRegex(tid, r"^TRV-\d{8}-\d{4}$")
        self.assertIn(tid, TICKETS)

    def test_pii_is_masked_in_response(self):
        r = book_ticket(
            origin="tehran", destination="mashhad",
            travel_date=_future_iso(5),
            full_name="Ali Rezaei",
            national_id="0012345678",
            phone="09123456789",
        )
        self.assertEqual(r["data"]["ticket"]["passenger"]["national_id"], "********78")
        self.assertEqual(r["data"]["ticket"]["passenger"]["phone"], "091******789")

    def test_same_city_rejected(self):
        r = book_ticket(
            origin="tehran", destination="tehran",
            travel_date=_future_iso(1),
            full_name="Ali Rezaei",
            national_id="0012345678",
            phone="09123456789",
        )
        self.assertEqual(r["status"], "error")
        self.assertEqual(r["error_code"], "SAME_CITY")

    def test_past_date_rejected(self):
        yesterday = (today_tehran() - timedelta(days=1)).isoformat()
        r = book_ticket(
            origin="tehran", destination="mashhad",
            travel_date=yesterday,
            full_name="Ali Rezaei",
            national_id="0012345678",
            phone="09123456789",
        )
        self.assertEqual(r["error_code"], "PAST_DATE")

    def test_invalid_date_format(self):
        r = book_ticket(
            origin="tehran", destination="mashhad",
            travel_date="2025/03/20",
            full_name="Ali Rezaei",
            national_id="0012345678",
            phone="09123456789",
        )
        self.assertEqual(r["error_code"], "INVALID_DATE_FORMAT")

    def test_invalid_national_id(self):
        r = book_ticket(
            origin="tehran", destination="mashhad",
            travel_date=_future_iso(1),
            full_name="Ali Rezaei",
            national_id="123",
            phone="09123456789",
        )
        self.assertEqual(r["error_code"], "INVALID_NATIONAL_ID")

    def test_invalid_phone(self):
        r = book_ticket(
            origin="tehran", destination="mashhad",
            travel_date=_future_iso(1),
            full_name="Ali Rezaei",
            national_id="0012345678",
            phone="12345",
        )
        self.assertEqual(r["error_code"], "INVALID_PHONE")

    def test_invalid_name(self):
        r = book_ticket(
            origin="tehran", destination="mashhad",
            travel_date=_future_iso(1),
            full_name="ع",
            national_id="0012345678",
            phone="09123456789",
        )
        self.assertEqual(r["error_code"], "INVALID_NAME")

    def test_unsupported_origin(self):
        r = book_ticket(
            origin="Paris", destination="mashhad",
            travel_date=_future_iso(1),
            full_name="Ali Rezaei",
            national_id="0012345678",
            phone="09123456789",
        )
        self.assertEqual(r["error_code"], "INVALID_ORIGIN")

    def test_unsupported_destination(self):
        r = book_ticket(
            origin="tehran", destination="Dubai",
            travel_date=_future_iso(1),
            full_name="Ali Rezaei",
            national_id="0012345678",
            phone="09123456789",
        )
        self.assertEqual(r["error_code"], "INVALID_DESTINATION")

    def test_capacity_limit(self):
        date = _future_iso(10)
        for i in range(CAPACITY_PER_ROUTE_PER_DAY):
            r = book_ticket(
                origin="tehran", destination="kish",
                travel_date=date,
                full_name=f"مسافر {i}",
                national_id=f"{i:010d}",
                phone="09123456789",
            )
            self.assertEqual(r["status"], "success", f"booking {i} failed: {r}")
        # 51st should fail
        r = book_ticket(
            origin="tehran", destination="kish",
            travel_date=date,
            full_name="مسافر اضافه",
            national_id="9999999999",
            phone="09123456789",
        )
        self.assertEqual(r["error_code"], "CAPACITY_FULL")

    def test_ticket_ids_are_unique(self):
        ids = set()
        for _ in range(5):
            r = book_ticket(
                origin="tehran", destination="mashhad",
                travel_date=_future_iso(20),
                full_name="Ali Rezaei",
                national_id="0012345678",
                phone="09123456789",
            )
            ids.add(r["data"]["ticket"]["ticket_id"])
        self.assertEqual(len(ids), 5)


# ─────────────────────────────────────────────
# Cancellation
# ─────────────────────────────────────────────

class TestCancellation(unittest.TestCase):
    def setUp(self):
        _reset()

    def _book(self, days_ahead: int) -> str:
        r = book_ticket(
            origin="tehran", destination="mashhad",
            travel_date=_future_iso(days_ahead),
            full_name="Ali Rezaei",
            national_id="0012345678",
            phone="09123456789",
        )
        self.assertEqual(r["status"], "success", r)
        return r["data"]["ticket"]["ticket_id"]

    def test_cancel_90_percent(self):
        # 5 days ahead is always > 48 hours regardless of time-of-day
        tid = self._book(days_ahead=5)
        r = cancel_ticket(ticket_id=tid, national_id="0012345678")
        self.assertEqual(r["status"], "success")
        self.assertEqual(r["data"]["refund_rate"], 0.90)
        self.assertEqual(TICKETS[tid].status, "cancelled")

    def test_cancel_wrong_nid(self):
        tid = self._book(days_ahead=5)
        r = cancel_ticket(ticket_id=tid, national_id="9999999999")
        self.assertEqual(r["error_code"], "NATIONAL_ID_MISMATCH")

    def test_cancel_not_found(self):
        r = cancel_ticket(ticket_id="TRV-99999999-9999", national_id="0012345678")
        self.assertEqual(r["error_code"], "TICKET_NOT_FOUND")

    def test_cancel_twice(self):
        tid = self._book(days_ahead=5)
        cancel_ticket(ticket_id=tid, national_id="0012345678")
        r = cancel_ticket(ticket_id=tid, national_id="0012345678")
        self.assertEqual(r["error_code"], "ALREADY_CANCELLED")

    def test_cancel_past_travel_date(self):
        from src.models import Passenger, Ticket
        passenger = Passenger("Old Traveler", "0012345678", "09123456789")
        tid = "TRV-20200101-0001"
        TICKETS[tid] = Ticket(
            ticket_id=tid,
            origin="tehran", destination="mashhad",
            travel_date="2020-01-01",
            departure_time="08:00", arrival_time="16:00",
            passenger=passenger, price=2_500_000,
        )
        r = cancel_ticket(ticket_id=tid, national_id="0012345678")
        self.assertEqual(r["error_code"], "TRAVEL_DATE_PASSED")


# ─────────────────────────────────────────────
# Lookup
# ─────────────────────────────────────────────

class TestLookup(unittest.TestCase):
    def setUp(self):
        _reset()

    def _book(self) -> str:
        r = book_ticket(
            origin="tehran", destination="mashhad",
            travel_date=_future_iso(5),
            full_name="Ali Rezaei",
            national_id="0012345678",
            phone="09123456789",
        )
        return r["data"]["ticket"]["ticket_id"]

    def test_lookup_ok(self):
        tid = self._book()
        r = get_ticket_info(ticket_id=tid, national_id="0012345678")
        self.assertEqual(r["status"], "success")
        self.assertEqual(r["data"]["ticket"]["ticket_id"], tid)
        self.assertEqual(r["data"]["ticket"]["passenger"]["national_id"], "********78")

    def test_lookup_wrong_nid(self):
        tid = self._book()
        r = get_ticket_info(ticket_id=tid, national_id="9999999999")
        self.assertEqual(r["error_code"], "NATIONAL_ID_MISMATCH")

    def test_lookup_not_found(self):
        r = get_ticket_info(ticket_id="TRV-99999999-9999", national_id="0012345678")
        self.assertEqual(r["error_code"], "TICKET_NOT_FOUND")


if __name__ == "__main__":
    unittest.main(verbosity=2)