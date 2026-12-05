# Interleaving: two bookings for R7, 12-14 Nov (P09 Step 2)

Before the constraint. Both requests run `BookingService.reserve` on PostgreSQL, READ COMMITTED,
HOTEL_SLOW_STEP=1. Maya starts at 0 ms, Omar 500 ms later.

| # | Time | Maya (request A) | Omar (request B) |
|---|---|---|---|
| 1 | 0 ms | `SELECT * FROM reservations` → no Confirmed row for R7 | |
| 2 | 0 ms | slow step (1 s) | |
| 3 | 500 ms | | `SELECT * FROM reservations` → no Confirmed row for R7 (A has not saved) |
| 4 | 500 ms | | slow step (1 s) |
| 5 | 1000 ms | `SELECT nextval('reservation_ids')` → 101 | |
| 6 | 1000 ms | `INSERT ... ('R101', 'Maya', 'R7', '2026-11-12', '2026-11-14', 'Confirmed'); COMMIT` | |
| 7 | 1500 ms | | `SELECT nextval('reservation_ids')` → 102 |
| 8 | 1500 ms | | `INSERT ... ('R102', 'Omar', 'R7', '2026-11-12', '2026-11-14', 'Confirmed'); COMMIT` |

Result: two Confirmed rows for R7 on the nights of 12 and 13 Nov.

**Anomaly: write skew.** Each request read the same set of rows, decided from it, and wrote a
*different* row. Neither write changed a row the other one read, so no row lock and no
READ COMMITTED rule stops it. (With `next_id = count + 1` both would also have tried R101;
the primary key would have refused the second, with 23505 and a 500, not a 409.)

**With the constraint:** step 8 fails with 23P01 `reservations_no_overlap`; Omar gets 409 Unavailable.
