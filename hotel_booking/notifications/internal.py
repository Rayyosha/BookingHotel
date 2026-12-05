from __future__ import annotations

import logging
import queue
import threading
import time

from hotel_booking.notifications import (
    Confirmation, ConfirmationRejected, NotificationCounts, NotificationSender,
)


class EmailSender:
    """Simulated email: no network. It keeps what it sent, so the demo can count the emails
    ("Confirmation emails sent: 2") without printing a line of its own.
    seconds > 0 makes every email that slow, like a provider on a bad day (HOTEL_EMAIL_SECONDS)."""

    def __init__(self, seconds: float = 0) -> None:
        self._seconds = seconds
        self._lock = threading.Lock()  # the API sends from several threads at once
        self.sent: list[Confirmation] = []

    def send_confirmation(self, confirmation: Confirmation) -> None:
        time.sleep(self._seconds)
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


_STOP = object()  # tells a worker to finish
log = logging.getLogger("hotel_booking.notifications")


class QueuedNotificationSender:
    """P10: a bounded queue in front of a real sender, and worker threads that empty it.

    send_confirmation only puts the confirmation in the queue, so a booking answers in
    milliseconds however slow the provider is. When the queue already holds `capacity`
    confirmations the new one is refused at once (ConfirmationRejected) and counted: memory
    stays bounded and the request does not wait. The booking itself is kept either way (R6).

    What it does not protect: the queue lives in this process's memory. kill -9, a crash or a
    power cut loses every confirmation still in it, without a trace (P17: transactional outbox)."""

    def __init__(self, sender: NotificationSender, capacity: int = 10, workers: int = 1) -> None:
        self._sender = sender
        self._queue: queue.Queue = queue.Queue(maxsize=capacity)
        self._lock = threading.Lock()
        self._accepted = self._rejected = self._completed = self._failed = 0
        self._closed = False
        self._workers = [threading.Thread(target=self._work, name=f"notifications-{n + 1}", daemon=True)
                         for n in range(workers)]
        for worker in self._workers:
            worker.start()

    def send_confirmation(self, confirmation: Confirmation) -> None:
        with self._lock:
            if self._closed:
                self._rejected += 1
                log.warning("Confirmation %s for %s rejected: the app is shutting down",
                            confirmation.reservation_id, confirmation.guest_email)
                raise ConfirmationRejected("the app is shutting down")
            try:
                self._queue.put_nowait(confirmation)
            except queue.Full:
                self._rejected += 1
                # R6: the failure is recorded (here, in the log) and the booking stays.
                log.warning("Confirmation %s for %s rejected: the queue is full (%d)",
                            confirmation.reservation_id, confirmation.guest_email, self._queue.maxsize)
                raise ConfirmationRejected(f"the queue already holds {self._queue.maxsize} confirmations") from None
            self._accepted += 1

    def _work(self) -> None:
        while True:
            confirmation = self._queue.get()
            try:
                if confirmation is _STOP:
                    return
                try:
                    self._sender.send_confirmation(confirmation)
                except Exception as error:
                    with self._lock:
                        self._failed += 1  # R6: a failed message never changes the booking
                    log.warning("Confirmation %s for %s failed: %s", confirmation.reservation_id,
                                confirmation.guest_email, error)
                with self._lock:
                    self._completed += 1
            finally:
                self._queue.task_done()

    def counts(self) -> NotificationCounts:
        with self._lock:
            # Ask the queue under the same lock, so the four numbers belong to one moment.
            return NotificationCounts(self._accepted, self._rejected, self._completed,
                                      self._queue.qsize())

    @property
    def failed(self) -> int:
        with self._lock:
            return self._failed

    def drain(self, timeout_seconds: float | None = None) -> NotificationCounts:
        """Shutdown: refuse new confirmations, send every one already accepted, stop the workers.
        With a timeout it gives up when the time is over (a provider that is down must not keep the
        app from stopping) and logs how many confirmations it is leaving unsent."""
        with self._lock:
            self._closed = True
        deadline = None if timeout_seconds is None else time.monotonic() + timeout_seconds
        gave_up = False
        # all_tasks_done shares the queue's own lock: nothing inside this block may ask the queue
        # anything else (qsize would wait for that same lock forever).
        with self._queue.all_tasks_done:
            while self._queue.unfinished_tasks:
                remaining = None if deadline is None else deadline - time.monotonic()
                if remaining is not None and remaining <= 0:
                    gave_up = True
                    break
                self._queue.all_tasks_done.wait(remaining)
        if gave_up:
            counts = self.counts()
            log.warning("Drain gave up after %.1f s: %d confirmation(s) never sent",
                        timeout_seconds, counts.accepted - counts.completed)
            return counts             # the workers are daemon threads: they end with the process
        for _ in self._workers:
            self._queue.put(_STOP)    # blocking put: the queue is empty now, so there is room
        for worker in self._workers:
            worker.join()
        return self.counts()
