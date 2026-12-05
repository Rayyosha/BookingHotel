# hotel_booking/api.py
"""The HTTP API: three endpoints that turn HTTP requests into BookingService calls and back,
and GET /stats with what the searches cost.

It lives outside the four modules and uses only their public contracts. main.py decides
which store the endpoints use, through unit_of_work.
"""
from __future__ import annotations

import hashlib
import re
import threading
import time
from contextlib import AbstractContextManager
from datetime import date
from pathlib import Path
from typing import Any, Callable

from fastapi import Body, FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response

from hotel_booking.api_cache import AvailabilityCache
from hotel_booking.api_reads import WINDOW_MS, PrimaryOnly, Reads
from hotel_booking.notifications import NotificationCounts
from hotel_booking.reservations import BookingResult, BookingService, DateRange, Guest, Reservation, ReservationStore
from hotel_booking.rooms import Room

# One request's work: "with unit_of_work() as service:" gives the endpoint a BookingService,
# and whatever changed is saved when the with-block ends.
UnitOfWork = Callable[[], AbstractContextManager[BookingService]]
# P10: the four counters of the confirmation queue, read at the moment GET /stats asks.
NotificationCountsSource = Callable[[], NotificationCounts]

FIELDS = ("guestName", "guestEmail", "room", "checkIn", "checkOut")
BODY_DETAIL = "The body must be JSON with guestName, guestEmail, room, checkIn and checkOut."
DATE_DETAIL = "checkIn and checkOut must be dates such as 2026-11-12."
# Longest accepted text for each field: anything longer is refused before it reaches the database.
MAX_LENGTHS = {"guestName": 100, "guestEmail": 254, "room": 20, "checkIn": 10, "checkOut": 10}
MAX_KEY_LENGTH = 255
EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
DATE_DETAILS = {
    "InvalidDates": "checkOut must be after checkIn.",
    "PastDates": "checkIn must be today or later.",
    "StayTooLong": "A stay is at most 30 nights.",
}
CONTRACT = Path(__file__).resolve().parent.parent / "docs" / "openapi.yaml"  # wherever the app is started from


class Stats:
    """The four counters of GET /stats. FastAPI runs requests on several threads at once,
    so a lock makes every += 1 exact."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counts = {"searches": 0, "databaseQueries": 0, "cacheHits": 0, "cacheMisses": 0}

    def add(self, name: str) -> None:
        with self._lock:
            self._counts[name] += 1

    def as_dict(self) -> dict[str, int]:
        with self._lock:
            return dict(self._counts)


class CountingReservationStore:
    """Passes every call on to the real store and counts it: each call is one question to the database."""

    def __init__(self, store: ReservationStore, stats: Stats) -> None:
        self._store = store
        self._stats = stats

    def next_id(self) -> str:
        self._stats.add("databaseQueries")
        return self._store.next_id()

    def add(self, reservation: Reservation) -> None:
        self._stats.add("databaseQueries")
        self._store.add(reservation)

    def get(self, reservation_id: str) -> Reservation | None:
        self._stats.add("databaseQueries")
        return self._store.get(reservation_id)

    def all(self) -> list[Reservation]:
        self._stats.add("databaseQueries")
        return self._store.all()

    def count(self) -> int:
        self._stats.add("databaseQueries")
        return self._store.count()

    def blocking(self, room: Room, stay: DateRange) -> list[Reservation]:
        self._stats.add("databaseQueries")
        return self._store.blocking(room, stay)


WROTE_AT_COOKIE = "hotel-wrote-at"   # P12: when this client last wrote, in ms
READ_FROM_HEADER = "Hotel-Read-From"  # P12: primary | replica (absent when Redis answered)


def problem(status: int, title: str, detail: str, headers: dict[str, str] | None = None) -> JSONResponse:
    """Problem details (RFC 9457): every error has the same three keys."""
    return JSONResponse({"title": title, "status": status, "detail": detail}, status,
                        headers=headers, media_type="application/problem+json")


def latest(*times_ms: str | None) -> str | None:
    """The latest of some millisecond times given as text (cookie, Redis), ignoring missing ones."""
    known = [t for t in times_ms if t and t.isdigit()]
    return max(known, key=int) if known else None


def remember_the_write(response: Response) -> Response:
    """P12: after a write, this client reads from the primary for the next 5 s (read-your-writes)."""
    response.set_cookie(WROTE_AT_COOKIE, str(int(time.time() * 1000)), max_age=WINDOW_MS // 1000,
                        path="/", samesite="lax", httponly=True)
    return response


def reservation_json(reservation: Reservation) -> dict[str, str]:
    return {"id": reservation.id, "guestName": reservation.guest.name, "guestEmail": reservation.guest.email,
            "room": reservation.room.number, "checkIn": reservation.stay.check_in.isoformat(),
            "checkOut": reservation.stay.check_out.isoformat(), "status": reservation.status.value}


def parse_date(text: Any) -> date | None:
    """A date written exactly like 2026-11-12, otherwise None."""
    if not isinstance(text, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", text):
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def bearer_token(authorization: str | None) -> str | None:
    """The token from "Authorization: Bearer <token>", or None."""
    if authorization and authorization.startswith("Bearer "):
        return authorization[len("Bearer "):].strip() or None
    return None


def body_problem(body: Any) -> str | None:
    """Why a booking body is refused (400 InvalidRequest), or None if it is fine."""
    if not isinstance(body, dict) or not all(isinstance(body.get(field), str) and body[field].strip()
                                             for field in FIELDS):
        return BODY_DETAIL
    too_long = [field for field in FIELDS if len(body[field]) > MAX_LENGTHS[field]]
    if too_long:
        return f"{too_long[0]} must be at most {MAX_LENGTHS[too_long[0]]} characters."
    if not EMAIL.fullmatch(body["guestEmail"]):
        return "guestEmail must be an email address such as maya@example.com."
    return None


def request_hash(body: dict) -> str:
    """P11: what a booking request asked for, so a reused Idempotency-Key can be told apart from a retry."""
    return hashlib.sha256("|".join(body[field] for field in FIELDS).encode("utf-8")).hexdigest()


def to_http(result: BookingResult) -> JSONResponse:
    """Turns a booking answer into an HTTP status code and a JSON body (L04)."""
    if result.accepted:
        # accessToken: the only time the guest sees it. Keep it: it opens and cancels the reservation.
        return JSONResponse({"id": result.reservation_id, "status": "Confirmed",
                             "notificationFailed": result.notification_failed,
                             "accessToken": result.access_token}, 201)
    if result.reason == "IdempotencyKeyReused":
        return problem(422, "IdempotencyKeyReused",
                       "This Idempotency-Key was already used for a different booking. Use a new key.")
    if result.reason == "Unavailable":
        return problem(409, "Unavailable", "The room is booked for at least one night of this stay.")
    return problem(400, "InvalidDates", DATE_DETAILS.get(result.reason, DATE_DETAILS["InvalidDates"]))


def create_app(rooms: list[Room], unit_of_work: UnitOfWork, stats: Stats, cache: AvailabilityCache,
               notification_counts: NotificationCountsSource | None = None,
               reads: Reads | None = None) -> FastAPI:
    # P12: writes always use unit_of_work (the primary); reads go where `reads` sends them.
    reads = reads if reads is not None else PrimaryOnly(unit_of_work)
    # docs/openapi.yaml is the contract, so FastAPI must not publish one of its own.
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)

    @app.exception_handler(RequestValidationError)
    def not_json(request, error) -> JSONResponse:
        return problem(400, "InvalidRequest", BODY_DETAIL)

    @app.get("/openapi.yaml")
    def contract() -> Response:
        return Response(CONTRACT.read_text(encoding="utf-8"), media_type="application/yaml")

    @app.get("/stats")
    def read_stats() -> JSONResponse:
        answer: dict[str, int] = stats.as_dict()
        if notification_counts is not None:  # P10: next to the cache counters
            counts = notification_counts()
            answer.update(notificationsAccepted=counts.accepted, notificationsRejected=counts.rejected,
                          notificationsCompleted=counts.completed, notificationsQueued=counts.queued)
        return JSONResponse(answer)

    @app.get("/rooms/availability")
    def find_free_rooms(request: Request, checkIn: str = "", checkOut: str = "", limit: str = "20",
                        after: str = "") -> JSONResponse:
        check_in, check_out = parse_date(checkIn), parse_date(checkOut)
        if check_in is None or check_out is None:
            return problem(400, "InvalidDates", DATE_DETAIL)
        stay = DateRange(check_in, check_out)
        if not stay.is_valid():
            return problem(400, "InvalidDates", DATE_DETAILS.get(result.reason, DATE_DETAILS["InvalidDates"]))
        if not re.fullmatch(r"[0-9]{1,3}", limit) or not 1 <= int(limit) <= 100:
            return problem(400, "InvalidRequest", "limit must be a whole number from 1 to 100.")

        stats.add("searches")
        # Cache-aside (L04): Redis first; only on a miss ask PostgreSQL, then keep a copy.
        key = cache.key(checkIn, checkOut)
        cached = cache.get(key)
        headers: dict[str, str] = {}
        if cached is not None:
            stats.add("cacheHits")
            numbers = cached.split(",")
            free = [room for room in rooms if room.number in numbers]
        else:
            stats.add("cacheMisses")
            # A copy goes into Redis for 30 s, so it must not come from a replica that is still
            # behind a booking: right after any change, read the primary (the read-your-writes
            # window, for everyone's searches); otherwise the replica as usual.
            wrote_at = latest(request.cookies.get(WROTE_AT_COOKIE), cache.changed_at())
            free, source = reads.read(wrote_at, lambda service: service.find_free_rooms(stay))
            headers[READ_FROM_HEADER] = source
            cache.set(key, ",".join(sorted(room.number for room in free)))
        # Cursor pagination (L04): the rooms after the last one the client has seen, in text order.
        rest = sorted((room for room in free if room.number > after), key=lambda room: room.number)
        page = rest[:int(limit)]
        return JSONResponse({
            "checkIn": checkIn, "checkOut": checkOut,
            "rooms": [{"number": room.number, "type": room.type} for room in page],
            "next": page[-1].number if len(rest) > len(page) else None,
        }, headers=headers)

    @app.post("/reservations")
    def reserve(body: Any = Body(None),
                idempotency_key: str | None = Header(None, alias="Idempotency-Key")) -> JSONResponse:
        refused = body_problem(body)
        if refused is not None:
            return problem(400, "InvalidRequest", refused)
        if idempotency_key is not None and not 1 <= len(idempotency_key) <= MAX_KEY_LENGTH:
            return problem(400, "InvalidRequest", f"Idempotency-Key must be 1 to {MAX_KEY_LENGTH} characters.")
        check_in, check_out = parse_date(body["checkIn"]), parse_date(body["checkOut"])
        if check_in is None or check_out is None:
            return problem(400, "InvalidDates", DATE_DETAIL)
        room = next((room for room in rooms if room.number == body["room"]), None)
        if room is None:
            return problem(400, "UnknownRoom", f"There is no room {body['room']}.")

        guest, stay = Guest(body["guestName"], body["guestEmail"]), DateRange(check_in, check_out)
        with unit_of_work() as service:
            if idempotency_key:  # P11: optional; without it, exactly the P10 behaviour
                result = service.reserve_once(idempotency_key, request_hash(body), guest, room, stay)
            else:
                result = service.reserve(guest, room, stay)
        if result.accepted:
            cache.invalidate()  # after the unit of work: the booking is saved in PostgreSQL
            return remember_the_write(to_http(result))
        return to_http(result)

    @app.get("/reservations/{reservation_id}")
    def view(reservation_id: str, request: Request,
             authorization: str | None = Header(None)) -> JSONResponse:
        """R5 (P12): the reservation page, read where `reads` sends it. Only the guest's access
        token opens it; without it the answer is the same 404 as for an id that does not exist."""
        token = bearer_token(authorization)
        reservation, source = reads.read(request.cookies.get(WROTE_AT_COOKIE),
                                         lambda service: service.find(reservation_id, token))
        headers = {READ_FROM_HEADER: source}
        if reservation is None:
            return problem(404, "NotFound", f"There is no reservation {reservation_id}.", headers)
        return JSONResponse(reservation_json(reservation), headers=headers)

    @app.delete("/reservations/{reservation_id}")
    def cancel(reservation_id: str, authorization: str | None = Header(None)) -> Response:
        with unit_of_work() as service:
            cancelled = service.cancel(reservation_id, bearer_token(authorization))
        if not cancelled:
            return problem(404, "NotFound", f"There is no confirmed reservation {reservation_id}.")
        cache.invalidate()  # after the unit of work: the cancel is saved in PostgreSQL
        return remember_the_write(Response(status_code=204))

    return app