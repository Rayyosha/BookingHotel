# BookingHotel

A small hotel booking app (rooms R7 Standard and R8 Deluxe) built step by step through the
practices P04–P12 of *Advanced Software Design and Architecture*: a modular monolith with an HTTP
API on PostgreSQL, a Redis cache, a bounded confirmation queue, idempotent booking and a read replica.
What each practice asks for is in [requirements.md](requirements.md); the decisions are in `docs/`.

## Run it

Python 3.10+ and Docker Desktop.

```bash
python3 -m venv .venv && source .venv/bin/activate
python -m pip install -r requirements.txt

docker compose up -d            # PostgreSQL primary (15432), replica (15433), Redis (6379)
python main.py                  # the API on http://localhost:5080
```

No Docker needed for these two:

```bash
python main.py --demo           # the nine demo lines (P04)
python main.py --race           # two guests book R7 at once: "Only one guest has R7."
```

`docker compose down` stops everything and keeps the data; `docker compose down -v` deletes it,
so `db/init.sql` runs again on the next start (needed after changing `db/init.sql`).

## Checks

```bash
python -m unittest              # the course's suite: 27 tests
lint-imports                    # the 3 architecture contracts between the modules
python -m unittest discover -s extra_tests   # beyond the course: 15 tests (7 need Docker)
```

GitHub Actions (`.github/workflows/checks.yml`) runs all of this, with Docker, on every push.

The course counts 27 + 3 = 30 checks at the end of P12. `extra_tests/` holds the checks added
after P12 (access tokens, input limits, and integration tests on the real PostgreSQL primary and
replica). The integration tests build a throwaway database `hotel_test` and drop it at the end;
without Docker they are skipped.

## The API

The contract is [docs/openapi.yaml](docs/openapi.yaml) (also served at `GET /openapi.yaml`).

| Request | Answer |
|---|---|
| `GET /rooms/availability?checkIn=2027-01-10&checkOut=2027-01-12` | 200, the free rooms |
| `POST /reservations` with `guestName, guestEmail, room, checkIn, checkOut` | 201 `{id, status, notificationFailed, accessToken}`; 409 Unavailable; 400; 422 |
| `GET /reservations/{id}` with `Authorization: Bearer <accessToken>` | 200, the reservation; 404 without the right token |
| `DELETE /reservations/{id}` with `Authorization: Bearer <accessToken>` | 204; 404 without the right token |
| `GET /stats` | search, cache and confirmation-queue counters |

Errors are RFC 9457 problem details: `{title, status, detail}`, compare `title`.
Send an `Idempotency-Key` header with a booking and the same key when you retry it: a retry gets
the first answer (and its token) back instead of 409.

```bash
curl -s -X POST -H "Content-Type: application/json" -H "Idempotency-Key: $(uuidgen)" \
     --data '{"guestName":"Maya","guestEmail":"maya@example.com","room":"R7","checkIn":"2027-01-10","checkOut":"2027-01-12"}' \
     http://localhost:5080/reservations
```

## Settings

| Variable | Default | What it does |
|---|---|---|
| `HOTEL_PORT` | 5080 | the API's port (a second instance: 5081) |
| `HOTEL_DB_HOST`, `HOTEL_DB_PORT` | localhost, 15432 | PostgreSQL primary |
| `HOTEL_REPLICA_HOST`, `HOTEL_REPLICA_PORT` | localhost, 15433 | PostgreSQL read replica |
| `HOTEL_DB_NAME`, `HOTEL_DB_USER`, `HOTEL_DB_PASSWORD` | hotel, hotel, hotel | database and login (the password is for the laptop only) |
| `HOTEL_REDIS_HOST`, `HOTEL_REDIS_PORT` | localhost, 6379 | Redis |
| `HOTEL_QUEUE_CAPACITY` | 10 | confirmations that may wait in the queue |
| `HOTEL_WORKERS` | 1 | threads that send confirmations |
| `HOTEL_EMAIL_SECONDS` | 0 | makes every (simulated) email that slow |
| `HOTEL_DRAIN_SECONDS` | 30 | on Ctrl+C, how long to keep sending queued confirmations before giving up |
| `HOTEL_SLOW_STEP` | 0 | seconds between the check and the save, to show the race |
| `HOTEL_TODAY` | today | bookings must start on or after this day; `2026-11-01` replays the course's November examples |

Ports 15432 and 15433 are used because 5432 and 5433 were taken on the development Mac.

## Tools

| Script | For |
|---|---|
| `tools/measure.py` | 1,000 searches, p95 with and without the cache (P08) |
| `tools/race_http.py` | two bookings at the same moment, one or two instances (P09) |
| `tools/p09/*.sql` | the `FOR UPDATE` and optimistic-version experiments in psql (P09) |
| `tools/burst.py` | 30 bookings in a row to fill the confirmation queue (P10) |

## Layout

```
hotel_booking/
  rooms/ reservations/ payments/ notifications/   four modules: public contract + internal code
  api.py api_cache.py api_reads.py api_retry.py   the HTTP API, outside the modules
main.py              the wiring: the only file that names the modules' internal classes
db/                  init.sql (tables, constraint, sequence, slot), pg_hba.conf
docs/                requirements (R1-R6), design notes, ADR-001..006, OpenAPI, measurements
tests/               the course's tests        extra_tests/   checks added after P12
```

## Known limits

Written down in the ADRs and kept on purpose for later practices: confirmations live in memory
and are lost on `kill -9`, and one may be queued before its booking commits (transactional outbox,
P17); there are no user accounts, only per-reservation tokens (P21); a stale replica answer can
sit in the Redis cache for up to 30 s; idempotency keys older than 24 h are removed only when the
same key comes back.
