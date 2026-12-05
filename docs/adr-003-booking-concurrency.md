# ADR-003: The database keeps the booking rule (exclusion constraint)

Status: Accepted, 5 December 2026

## Context
S2: 100 pairs of guests book the same room and night at the same moment, 0 double bookings.
BookingService checks for a clash and then saves: two separate statements. Two requests that
both check before either one saves are both accepted (docs/interleaving.md). P08 made the
search fast, but did not touch this. The app may run as more than one process (HOTEL_PORT=5081).

## Decision
PostgreSQL keeps the rule with the exclusion constraint `reservations_no_overlap`:
no two Confirmed rows for the same room whose `daterange(check_in, check_out, '[)')` overlap.
The store turns SQLSTATE 23P01 on that constraint (and only that) into `OverlapRejected`;
BookingService answers Unavailable; the API answers 409. The pre-check stays as a convenience:
it refuses most clashes without trying to save, but the promise is the constraint.
Reservation ids come from the sequence `reservation_ids`, not from counting rows.

## Rejected
- In-process lock: fixes `--race` in one process; a second instance double-books again.
- `SELECT ... FOR UPDATE` on room_booking_guard: correct across processes, but every booking
  of a room waits for the one in front of it, and every code path must remember to take the lock.
- Optimistic version on room_booking_guard: nobody waits, but the loser rolls back and does the
  whole booking again (bounded retry), and again every code path must remember to bump the version.

## Consequences
+ The rule cannot be forgotten: a new endpoint, a script or a psql INSERT is refused too.
+ Works with any number of app instances; no lock to hold while waiting.
- Needs btree_gist and a PostgreSQL-specific constraint; the in-memory store repeats the rule under a lock.
- The loser has already used a sequence number, so ids can have gaps (R101, R103).

## Revisit when
The rule stops being "one room, one night": for example room types with several identical rooms
(count, not overlap), or reservations move to a database without exclusion constraints.
