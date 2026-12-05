from __future__ import annotations

import threading

from hotel_booking.notifications import Confirmation


class EmailSender:
    """Simulated email: no network. It keeps what it sent, so the demo can count the emails
    ("Confirmation emails sent: 2") without printing a line of its own."""

    def __init__(self) -> None:
        self._lock = threading.Lock()  # the API sends from several threads at once
        self.sent: list[Confirmation] = []

    def send_confirmation(self, confirmation: Confirmation) -> None:
        with self._lock:
            self.sent.append(confirmation)


class SmsSender:
    """Simulated SMS (S5): swapping EmailSender for SmsSender changes only the wiring in main.py."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.sent: list[Confirmation] = []

    def send_confirmation(self, confirmation: Confirmation) -> None:
        with self._lock:
            self.sent.append(confirmation)
