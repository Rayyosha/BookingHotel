# P03 design notes

## Why design before code

Low-level design kod yozishdan oldin qaysi sinflar (masalan, Guest, Room,
Reservation) bo'lishini, har bir sinf qanday ma'lumot saqlashini va qanday
metodlarga ega bo'lishini, hamda qaysi sinf qaysi sinfni chaqirishini hal qiladi.

## Class diagram
```
Guest 1 ──── 0..* Reservation 0..* ──── 1 Room
                    │ 1
                    ◆ (composition)
                    │ 1
                 DateRange [check_in, check_out)

BookingService ──uses──> ReservationStore (interface)  ──> keeps 0..* Reservation
BookingService ──uses──> NotificationSender (interface) ──> sends 1 Confirmation per Reservation
```
- Room: number, type. Knows nothing about bookings.
- DateRange: check_in, check_out, half-open `[check_in, check_out)`; `is_valid()`, `overlaps()`.
- Reservation: id, guest, room, stay, status (Confirmed | Cancelled); `blocks(room, stay)`.
- Notification (Confirmation): reservation id, guest email, room number, dates; sent, never stored by Reservation.
- Composition, not inheritance: a Reservation *has* a DateRange (it lives and dies with the reservation);
  Email and SMS senders *implement* one interface instead of inheriting from a base sender with booking code.

## Booking sequence
```
Guest -> BookingService: reserve(Maya, R7, 12-14 Nov)
BookingService -> DateRange: is_valid()                      false -> InvalidDates
BookingService -> ReservationStore: all()
BookingService -> Reservation: blocks(R7, 12-14) for each    any true -> Unavailable   ("no free room" path)
BookingService -> ReservationStore: add(R101 Confirmed)
BookingService -> NotificationSender: send_confirmation(R101) fails -> notification_failed, booking kept (R6)
BookingService -> Guest: Accepted R101
```
Worked example: R7 is free 12-14 Nov. Maya 12-14 -> Accepted R101. Omar 13-15 -> Unavailable (the night of the 13th).

## Invariant
For every room, the Confirmed reservations' `[check_in, check_out)` ranges never overlap, and every
reservation has check_out > check_in. (P09 makes PostgreSQL keep it: reservations_no_overlap.)

# P04 design notes

## Refactoring
Refactoring changes how the code is organised, but not what the app does for the guest.

Must stay the same:
- The tests: all of them still pass after every move.
- The demo output: the same nine lines (python main.py --demo).
- The race demo: still shows "Double booking!" (refactoring does not fix bugs).

## Before / after dependencies
```
Before:  BookingService ──> InMemoryReservationStore (concrete)
         BookingService ──> EmailSender (concrete)

After:   BookingService ──> ReservationStore   (interface) <── InMemoryReservationStore
         BookingService ──> NotificationSender (interface) <── EmailSender, SmsSender
         main.py (wiring) creates the concrete classes and passes them in.
```

## What our code breaks
- BookingService asked for exactly ReservationStore (D: dependency inversion).
  In P07 we would have to edit BookingService just to use a database.
- BookingService asked for exactly EmailSender (D and O). Adding SMS would mean
  editing BookingService.

## Proof
- Tests: 8 passing
- Demo: same output as before the refactoring
- Race: still double-books (fixed later, in P09)

# P05 design notes

## Contexts on paper
- docs/quality-scenarios.md: six stakeholders, S1-S6, each with a number in its Measure.
- docs/contexts.md: 18 words, four contexts (Rooms, Reservations, Payments, Notifications), Same word
  different meaning (Room, Status, Cancel), eight rule cards with one owner each, three borders.
- docs/diagrams.drawio, page "Context map": Reservations (green) asks Rooms and Payments, announces
  ReservationConfirmed to Notifications (five fields).
- Code unchanged: 8 tests green.




# P06 design notes

## Before
- Tests: 8 passing
- Demo: the nine lines match the expected output
- Race: still double-books (Double booking!)

## Modules
| Module | Public contract | Internal code |
|---|---|---|
| rooms | Room, RoomCatalog | InMemoryRoomCatalog, PostgresRoomCatalog |
| reservations | BookingService, ReservationStore, DateRange, Guest, Reservation | InMemoryReservationStore, PostgresReservationStore |
| payments | PaymentService, PaymentStatus (amounts in cents) | SimulatedPaymentService |
| notifications | Confirmation, NotificationSender | EmailSender, SmsSender |

main.py is the wiring: the only app file that names internal classes. docs/diagrams.drawio, page "Modules".

## Architecture rules
1. Reservations uses only the public contracts of other modules (never their internal code).
2. Rooms does not depend on any other module.
3. Payments and Notifications never depend on Reservations.

## Broken on purpose
Rule 1 failed ("Reservations uses only the public contracts of other modules").
The message named hotel_booking.reservations.booking -> hotel_booking.notifications.internal (l.11).
I removed the line and all checks were green again.

## After
- Tests: 8 passing, 3 import-linter contracts kept
- Demo: same output as Before
- Race: python main.py --race still double-books (Double booking!)

# P07 design notes
## API decisions
- Free rooms come in text order of the room number (R10 comes before R7), and "after" compares text too.
- Clients compare the error "title"; "detail" is a sentence for people and may change.
- The room type is catalog data from the rooms table, not a fixed list.

## Docker
Port 5432 was taken on my Mac, so docker-compose.yml publishes PostgreSQL on 15432.

## API tests
- Search: GET /rooms/availability -> 200 with R7 and R8
- Book twice: POST Maya -> 201 R101, POST Omar -> 409 Unavailable
- Wrong dates: POST with checkOut = checkIn -> 400 InvalidDates (problem+json)
- Cancel twice: DELETE R101 -> 204, then 404 NotFound


## After
- Checks: 12 tests green (8 booking + 4 API), 3 import-linter contracts kept
- Seven API answers match the contract (docs/api-check.md)
- Restart check: the booking survives a restart, it lives in PostgreSQL

# P08 design notes

## Cache rule
Booking never reads the cache: BookingService always asks PostgreSQL.

## Cache decisions
- Key availability:v{version}:{checkIn}:{checkOut}, TTL 30 s, only the free-room search is cached.
- A successful POST (201) and DELETE (204) raise availability:version, after the unit of work has saved.
- Redis port 6379 (HOTEL_REDIS_PORT if taken); PostgreSQL stays on 15432.

## After
- Checks: 14 tests green (8 booking + 6 API), 3 import-linter contracts kept
- Measurements: no cache vs cache-aside (see docs/cache-experiment.md)
- Stale result: seen without invalidation, fixed with the version number

# P09 design notes

## Reproduce
- `HOTEL_SLOW_STEP=1 python main.py`, then `python tools/race_http.py`: before the constraint, two 201 and two Confirmed rows for R7 12-14 Nov.
- Ids now come from the sequence `reservation_ids` (counting rows was a second race: both requests got R101).
- The SQL of both requests in time order: docs/interleaving.md (anomaly: write skew).

## Fixes tried
1. In-process lock (InMemoryReservationStore): `python main.py --race` -> "Only one guest has R7."
2. Second instance (`HOTEL_PORT=5081`): the lock of one process does not stop the other one -> double booking came back.
3. `SELECT ... FOR UPDATE` on room_booking_guard (tools/p09/for_update.sql, two psql sessions, 1 s slow step):
   the winner booked; the loser's FOR UPDATE waited 1015.6 ms, then its check saw the booking -> refused.
4. Optimistic version on room_booking_guard (tools/p09/optimistic.sql): both read version 0; the winner's
   `UPDATE ... WHERE version = 0` changed 1 row -> booked; the loser's changed 0 rows -> ROLLBACK, start again,
   attempt 2 saw version 1 and the booking -> Unavailable. Nobody waited for a lock; the loser did the work twice
   (1012 ms in all).
5. Chosen: the exclusion constraint `reservations_no_overlap`. The database keeps the rule; SQLSTATE 23P01 on that
   constraint -> OverlapRejected -> Unavailable -> 409. Other errors (23505 duplicate id) are not hidden. ADR-003.

## After
- Checks: 16 tests green (9 booking + 7 API), 3 import-linter contracts kept = 19
- Demo: the same nine lines
- Race: `python main.py --race` -> "Only one guest has R7."
- race_http.py, one instance and two instances (HOTEL_SLOW_STEP=1): one 201, one 409, one Confirmed row
- psql INSERT of an overlapping row: conflicting key value violates exclusion constraint "reservations_no_overlap"


# P10 design notes

## Before
- HOTEL_EMAIL_SECONDS=1: a booking takes ~1.02 s (docs/queue-trace.md), the booking itself a few ms.

## Queue
- `QueuedNotificationSender` in notifications/internal.py wraps the `NotificationSender` contract; BookingService is not edited (S5).
- `NotificationCounts` is part of the Notifications contract; GET /stats shows notificationsAccepted, notificationsRejected,
  notificationsCompleted, notificationsQueued next to the cache counters.
- Capacity HOTEL_QUEUE_CAPACITY (default 10), HOTEL_WORKERS (default 1). A full queue refuses the confirmation, never the booking.

## Concurrency model
Chosen: bounded queue + worker. The work is independent, short, waits on I/O, and nobody waits for its result.
1. Actor: rejected, each confirmation has no identity or state of its own to protect.
2. Reactive pipeline: rejected, single items, no stream to transform; the bound already gives backpressure.
3. Fork–join: rejected, there is no large job to split and nobody joins the result.
4. Structured concurrency: rejected, it keeps the email inside the request's scope, the thing we remove.
5. STM: rejected, there is no shared memory to update together beyond one queue and four counters.

Limit of the choice: the queue lives in memory; kill -9 loses what is queued (P17: transactional outbox).

## After
- Checks: 19 tests green (9 booking + 7 API + 3 queue), 3 import-linter contracts kept = 22
- Burst of 30, capacity 10: {"accepted":11,"rejected":19,"completed":0,"queued":10}, all 30 bookings 201
- Ctrl+C drains (11.1 s for 10 queued); kill -9 loses the queue
- Demo: the same nine lines; race: "Only one guest has R7."

# P11 design notes

## The failing retry
- test_a_retry_after_a_lost_answer_gets_the_same_booking: Maya's answer is lost, she retries with the same key -> 409 Unavailable (her own booking blocks her). Expected 201 R101.
- Reused key: the same Idempotency-Key with a different body -> 422 IdempotencyKeyReused (request_hash = sha256 of guestName|guestEmail|room|checkIn|checkOut).
- Retry helper (hotel_booking/api_retry.py): with_backoff, ceiling 100 -> 200 -> ... -> 3200 ms, each wait random(0, ceiling), stops when the next wait would pass the deadline. Tests inject wait, sleep and now.

## After
- Checks: 23 tests green (9 booking + 9 API + 3 queue + 2 retry), 3 import-linter contracts kept = 26
- The failing retry test is green: the retry gets 201 R101
- On PostgreSQL (HOTEL_SLOW_STEP=1): two copies of Maya's request with key k1 at the same moment -> both 201 R101, one row;
  a later retry -> 201 R101; Omar with key k2 on a booked night -> 409, key k2 released;
  two different keys for overlapping R8 stays at the same moment -> one 201, one 409 (constraint), loser's key released
- Demo: the same nine lines; race: "Only one guest has R7."
- ADR-005

# P12 design notes

## Replica
- docker-compose.yml: `replica` (postgres:18, pg_basebackup -R -X stream -S replica on first start), port 15433
  (5433 is taken on my Mac, like 5432 in P07; HOTEL_REPLICA_PORT). db/pg_hba.conf lets `hotel` replicate;
  max_slot_wal_keep_size=1GB; init.sql creates the slot `replica`.
- Checks: pg_stat_replication -> walreceiver | streaming | async; replica pg_is_in_recovery() -> t;
  INSERT on the replica -> cannot execute INSERT in a read-only transaction; logs: started streaming WAL from primary.

## Reads from the replica (the bug)
- GET /reservations/{id} (R5), a second engine on HOTEL_REPLICA_PORT, header Hotel-Read-From: primary|replica
  (absent when Redis answered). Cache-miss searches and the reservation page read the replica; every write goes to the primary.
- Live: replica `pg_wal_replay_pause()` -> POST Maya 201 R101 -> GET /reservations/R101 -> 404 NotFound,
  Hotel-Read-From: replica. After `pg_wal_replay_resume()`: 200.
- Failing test: test_a_guest_sees_her_own_booking_while_the_replica_is_behind (200 != 404).

## Read-your-writes
- Every write (201, 204) sets `hotel-wrote-at=<ms>; Max-Age=5; Path=/; SameSite=lax; HttpOnly`.
- `ReadYourWrites` (hotel_booking/api_reads.py): cookie younger than 5 s -> primary; otherwise replica;
  replica down (OperationalError) -> primary. The failing test is green; +3 tests -> 27 tests + 3 contracts = 30. openapi 1.4.0.
- Live, replay paused: Nora books R102 -> with her cookie 200 primary; someone else 404 replica;
  Nora after 5 s 404 replica (the window is shorter than this pause: see ADR-006).

## After
- Checks: 27 tests green (9 booking + 9 API + 3 queue + 2 retry + 4 replica), 3 import-linter contracts kept = 30
- `docker compose ps`: db, replica, cache running; pg_stat_replication -> async; synchronous_commit -> on (async)
- docs/replica-lag.md: lag, replica stopped, remote_apply hang and commit cost; ADR-006
- Demo: the same nine lines; race: "Only one guest has R7."

# After P12: hardening

Found in a review after P12 and fixed (the course numbering is unchanged):
- Anyone could read or cancel any reservation by its id: every booking now gets an accessToken (only its
  sha256 is stored); GET and DELETE need `Authorization: Bearer <token>`, otherwise the same 404 as a missing id.
- A stay in the past was accepted: checkIn must be today or later (HOTEL_TODAY replays the November 2026 examples).
- Input checks: guestEmail must be an address; length limits on every field and on Idempotency-Key; at most 30 nights.
- GET /openapi.yaml failed (500) when the app was started from another folder: the path is now absolute.
- PostgreSQL behaviour had only manual checks: extra_tests/test_postgres.py runs it against the real primary
  and replica on a throwaway database. Removing the savepoint around the INSERT makes two of them fail.
- README: how to run, check, configure and call the app.
- The course suite stays 27 tests + 3 contracts = 30; extra_tests/ adds 15 (8 without Docker).
- Search and booking asked for every reservation (`store.all()`): now `blocking(room, stay)`, one indexed
  question per room (Index Scan on reservations_no_overlap); the GET /stats counts of P08 are unchanged.
- Idempotency keys older than 24 h are removed by every claim (index on created_at), not only when reused.
- Ctrl+C drain waits at most HOTEL_DRAIN_SECONDS and reports what it leaves; rejected and failed
  confirmations are logged with their reservation id (R6).
- A stale replica answer could be cached for 30 s: for 5 s after any booking or cancel, cache-miss searches
  read the primary (`availability:changed-at` in Redis). TTL 30 s and "miss -> replica" are unchanged otherwise.
- Addresses and login from the environment: HOTEL_DB_HOST, HOTEL_REPLICA_HOST, HOTEL_DB_NAME, HOTEL_DB_USER,
  HOTEL_DB_PASSWORD, HOTEL_REDIS_HOST (defaults: the laptop's docker-compose.yml).

