from __future__ import annotations

from hotel_booking.payments import PaymentStatus


class SimulatedPaymentService:
    """Simulated: no card and no network. A positive amount is Paid; anything else is Declined."""

    def take_deposit(self, reservation_id: str, amount_cents: int) -> PaymentStatus:
        return PaymentStatus.PAID if amount_cents > 0 else PaymentStatus.DECLINED