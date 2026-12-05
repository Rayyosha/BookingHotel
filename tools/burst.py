"""Sends 30 bookings one after another, then shows what happened to their confirmations (P10).

  python tools/burst.py                          30 bookings to http://localhost:5080
  python tools/burst.py http://localhost:5080 --wait 12
                                                 ... and read GET /stats again after 12 s

Every booking is for R7, one night each, starting on 1 Jan 2027, so no two of them share a night:
each one should be 201. Start the app with HOTEL_EMAIL_SECONDS=1 to see the queue fill up.
Run it against a fresh database (docker compose down -v && docker compose up -d), or the nights
are already booked from an earlier run.
"""
from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from datetime import date, timedelta

BOOKINGS = 30
NAMES = ("notificationsAccepted", "notificationsRejected", "notificationsCompleted", "notificationsQueued")


def post(base: str, body: dict) -> tuple[int, dict]:
    request = urllib.request.Request(f"{base}/reservations", method="POST", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read())


def notification_stats(base: str) -> str:
    with urllib.request.urlopen(f"{base}/stats") as response:
        stats = json.loads(response.read())
    short = {name.removeprefix("notifications").lower(): stats[name] for name in NAMES}
    return json.dumps(short, separators=(",", ":"))


def main() -> None:
    base = next((a for a in sys.argv[1:] if a.startswith("http")), "http://localhost:5080")
    wait = float(sys.argv[sys.argv.index("--wait") + 1]) if "--wait" in sys.argv else 0

    statuses: Counter[int] = Counter()
    failed = 0
    times = []
    started = time.perf_counter()
    for n in range(BOOKINGS):
        night = date(2027, 1, 1) + timedelta(days=n)
        body = {"guestName": f"Guest {n + 1}", "guestEmail": f"guest{n + 1}@example.com", "room": "R7",
                "checkIn": night.isoformat(), "checkOut": (night + timedelta(days=1)).isoformat()}
        start = time.perf_counter()
        status, answer = post(base, body)
        times.append((time.perf_counter() - start) * 1000)
        statuses[status] += 1
        failed += bool(answer.get("notificationFailed"))
    total = time.perf_counter() - started

    times.sort()
    print(f"{BOOKINGS} bookings in {total:.2f} s: " + ", ".join(f"{n} x {s}" for s, n in sorted(statuses.items())))
    print(f"Per booking: fastest {times[0]:.1f} ms ... slowest {times[-1]:.1f} ms; notificationFailed: {failed}")
    print(f"GET /stats right after: {notification_stats(base)}")
    if wait:
        time.sleep(wait)
        print(f"GET /stats {wait:g} s later:  {notification_stats(base)}")


if __name__ == "__main__":
    main()
