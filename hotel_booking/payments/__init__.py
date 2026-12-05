"""Payments: deposits and whether they were paid. Public contract: PaymentStatus and PaymentService."""
from __future__ import annotations

from enum import Enum
from typing import Protocol


class PaymentStatus(Enum):
    PAID = "Paid"
    DECLINED = "Declined"


class PaymentService(Protocol):
    """Booking does not call it yet: the booking saga uses it in P17."""

    def take_deposit(self, reservation_id: str, amount_cents: int) -> PaymentStatus:
        """amount_cents: whole cents (12000 = 120.00), so no rounding error ever enters a sum."""
        ...