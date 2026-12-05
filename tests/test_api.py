"""API testlari (P07: 4, P08: 2, P09: 1): HTTP kirish, HTTP chiqish, bronlar xotiradagi ro'yxatda.

Ishga tushirish (loyiha papkasidan):  python -m unittest -v
"""
import threading
import time
import unittest
from contextlib import contextmanager

from fastapi.testclient import TestClient

from hotel_booking.api import CountingReservationStore, Stats, create_app
from hotel_booking.api_cache import AvailabilityCache
from hotel_booking.notifications.internal import EmailSender
from datetime import date

from hotel_booking.reservations import BookingService, DateRange
from hotel_booking.reservations.internal import InMemoryIdempotencyKeys, InMemoryReservationStore
from hotel_booking.rooms import Room

R7 = Room("R7", "Standard")
R8 = Room("R8", "Deluxe")
SEARCH = "/rooms/availability?checkIn=2026-11-12&checkOut=2026-11-14"
MAYA = {"guestName": "Maya", "guestEmail": "maya@example.com", "room": "R7", "checkIn": "2026-11-12", "checkOut": "2026-11-14"}
MAYA_STAY = DateRange(date(2026, 11, 12), date(2026, 11, 14))
TODAY = date(2026, 11, 1)  # the course's examples are in November 2026
OMAR = {"guestName": "Omar", "guestEmail": "omar@example.com", "room": "R7", "checkIn": "2026-11-13", "checkOut": "2026-11-15"}


BOTH_FREE = ('{"checkIn":"2026-11-12","checkOut":"2026-11-14","rooms":[{"number":"R7","type":"Standard"},'
             '{"number":"R8","type":"Deluxe"}],"next":null}')
ONLY_R8 = '{"checkIn":"2026-11-12","checkOut":"2026-11-14","rooms":[{"number":"R8","type":"Deluxe"}],"next":null}'


def auth(booked) -> dict[str, str]:
    """The header that opens the reservation a 201 answer created."""
    return {"Authorization": f"Bearer {booked.json()['accessToken']}"}


class InMemoryKeyValueStore:
    """Redis's three commands on a dictionary. The tests run in a second, so the 30 s TTL never ends."""

    def __init__(self) -> None:
        self._values: dict[str, str] = {}

    def get(self, key: str) -> str | None:
        return self._values.get(key)

    def set(self, key: str, value: str, ttl_seconds: int) -> None:
        self._values[key] = value

    def increment(self, key: str) -> None:
        self._values[key] = str(int(self._values.get(key, "0")) + 1)


def new_client(slow_step: float = 0, store: InMemoryReservationStore | None = None) -> TestClient:
    """Xotiradagi store va kesh bilan web ilova; TestClient so'rovlarni tarmoqsiz yuboradi."""
    stats = Stats()
    store = store if store is not None else InMemoryReservationStore()
    service = BookingService([R7, R8], CountingReservationStore(store, stats), EmailSender(),
                             slow_step_seconds=slow_step, keys=InMemoryIdempotencyKeys(), today=lambda: TODAY)

    @contextmanager
    def unit_of_work():
        yield service  # xotiradagi ro'yxatni so'rov oxirida saqlash shart emas

    return TestClient(create_app([R7, R8], unit_of_work, stats, AvailabilityCache(InMemoryKeyValueStore())))


class ApiTests(unittest.TestCase):
    def test_search_answers_200_with_the_free_rooms(self):
        response = new_client().get(SEARCH)
        self.assertEqual(200, response.status_code)
        self.assertEqual('{"checkIn":"2026-11-12","checkOut":"2026-11-14","rooms":[{"number":"R7","type":"Standard"},'
                         '{"number":"R8","type":"Deluxe"}],"next":null}', response.text)

    def test_booking_answers_201_then_409_for_a_shared_night(self):
        client = new_client()
        first = client.post("/reservations", json=MAYA)
        self.assertEqual(201, first.status_code)
        self.assertEqual({"id": "R101", "status": "Confirmed", "notificationFailed": False},
                         {k: v for k, v in first.json().items() if k != "accessToken"})
        self.assertGreaterEqual(len(first.json()["accessToken"]), 32)
        second = client.post("/reservations", json=OMAR)
        self.assertEqual(409, second.status_code)
        self.assertEqual("Unavailable", second.json()["title"])

    def test_wrong_dates_answer_400_with_problem_details(self):
        response = new_client().post("/reservations", json={**OMAR, "room": "R8", "checkIn": "2026-11-15", "checkOut": "2026-11-15"})
        self.assertEqual(400, response.status_code)
        self.assertEqual("application/problem+json", response.headers["content-type"])
        self.assertEqual('{"title":"InvalidDates","status":400,"detail":"checkOut must be after checkIn."}', response.text)

    def test_cancel_answers_204_then_404(self):
        client = new_client()
        maya = auth(client.post("/reservations", json=MAYA))
        self.assertEqual(204, client.delete("/reservations/R101", headers=maya).status_code)
        second = client.delete("/reservations/R101", headers=maya)
        self.assertEqual(404, second.status_code)
        self.assertEqual("NotFound", second.json()["title"])

    def test_the_second_search_is_answered_by_the_cache(self):
        client = new_client()
        first = client.get(SEARCH)
        second = client.get(SEARCH)
        self.assertEqual(first.text, second.text)
        self.assertEqual('{"searches":2,"databaseQueries":2,"cacheHits":1,"cacheMisses":1}', client.get("/stats").text)

    def test_a_booking_and_a_cancel_make_the_next_search_fresh(self):
        client = new_client()
        self.assertEqual(BOTH_FREE, client.get(SEARCH).text)
        booked = client.post("/reservations", json=MAYA)
        self.assertEqual(201, booked.status_code)
        self.assertEqual(ONLY_R8, client.get(SEARCH).text)
        self.assertEqual(204, client.delete("/reservations/R101", headers=auth(booked)).status_code)
        self.assertEqual(BOTH_FREE, client.get(SEARCH).text)

    def test_two_bookings_at_the_same_moment_give_the_room_one_reservation(self):
        # P09: both requests pass the check during the slow step; the store lets only one save.
        store = InMemoryReservationStore()
        client = new_client(slow_step=0.3, store=store)
        statuses: dict[str, int] = {}
        maya = threading.Thread(target=lambda: statuses.update(Maya=client.post("/reservations", json=MAYA).status_code))
        omar = threading.Thread(target=lambda: statuses.update(
            Omar=client.post("/reservations", json={**MAYA, "guestName": "Omar", "guestEmail": "omar@example.com"}).status_code))
        maya.start()
        time.sleep(0.1)  # Omar clicks a moment after Maya, while Maya is still in the slow step
        omar.start()
        maya.join()
        omar.join()
        self.assertEqual([201, 409], [statuses["Maya"], statuses["Omar"]])
        self.assertEqual(1, sum(1 for r in store.all() if r.blocks(R7, MAYA_STAY)))

    def test_a_retry_after_a_lost_answer_gets_the_same_booking(self):
        # P11: Maya's first answer is lost on the way back; she presses Book again with the same key.
        client = new_client()
        first = client.post("/reservations", json=MAYA, headers={"Idempotency-Key": "maya-r7-1"})  # answer lost
        retry = client.post("/reservations", json=MAYA, headers={"Idempotency-Key": "maya-r7-1"})
        self.assertEqual(201, retry.status_code)
        self.assertEqual("R101", retry.json()["id"])
        self.assertEqual(first.json()["accessToken"], retry.json()["accessToken"])  # the lost token comes back

    def test_a_key_reused_for_a_different_booking_is_refused_with_422(self):
        client = new_client()
        self.assertEqual(201, client.post("/reservations", json=MAYA, headers={"Idempotency-Key": "k1"}).status_code)
        other = client.post("/reservations", json={**MAYA, "room": "R8"}, headers={"Idempotency-Key": "k1"})
        self.assertEqual(422, other.status_code)
        self.assertEqual("application/problem+json", other.headers["content-type"])
        self.assertEqual("IdempotencyKeyReused", other.json()["title"])
        self.assertEqual(ONLY_R8, client.get(SEARCH).text)  # R8 was not booked


if __name__ == "__main__":
    unittest.main()