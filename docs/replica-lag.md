# Replica lag (P12)

Measured on my Mac: primary and replica in Docker (postgres:18), asynchronous streaming.
On the primary:
```sql
SELECT replay_lag, pg_wal_lsn_diff(pg_current_wal_lsn(), replay_lsn) AS bytes_behind FROM pg_stat_replication;
CREATE TABLE lag_test (id int, note text);
INSERT INTO lag_test SELECT g, repeat('x', 100) FROM generate_series(1, 200000) g;   -- the burst
```

## Measurements
| When | Time | replay_lag | bytes_behind |
|---|---|---|---|
| Quiet | 10:54:54.401 | 2.5 ms | 0 B |
| Right after burst 1 (200,000 rows, 152.5 ms) | 10:54:54.558 | 70.9 ms | 16,123,632 B (15.4 MB) |
| 1 s later | 10:54:55.561 | 62.1 ms | 0 B |
| Right after burst 2 (191.2 ms) | 10:54:55.754 | 51.1 ms | 25,293,024 B (24.1 MB) |
| Right after burst 3 (142.9 ms) | 10:54:55.898 | **6.8 ms** | **29,996,688 B (28.6 MB)** |
| 1 s later | 10:54:56.906 | **96.6 ms** | **0 B** |

Burst times: 152.5 ms, 191.2 ms, 142.9 ms.

## Conclusion
- `bytes_behind` is trustworthy: it is 0 when the replica has everything and grows with every burst.
- `replay_lag` lies right after a burst: 28.6 MB behind, it said 6.8 ms; fully caught up a second
  later, it said 96.6 ms. It describes the last commit the replica has replayed and reported,
  not how much is still waiting, and it is only refreshed when the replica reports.
- A replica that is a second behind is fine for a search, never for "show me the booking I just made".

## When a machine stops (Step 5)
- **Replica stopped** (`docker compose stop replica`): GET /reservations/R101 and a search answered 200 with
  `Hotel-Read-From: primary`; a booking answered 201 in 7.4 ms. After `docker compose start replica` it
  caught up from the slot and reads went back to `replica`. Bookings never need the replica.
- **Primary waits for the replica** (`synchronous_standby_names = '*'`, `synchronous_commit = remote_apply`),
  replica stopped: the booking's COMMIT hung in `wait_event = SyncRep`; `curl --max-time 10` gave up after
  10.0 s with no answer, and other sessions could not see the row yet. After switching the primary back to
  async the row was there (R104 Omar Confirmed): the guest got no answer, but the booking was saved, the P11
  lost-answer case. Omar's retry with the same Idempotency-Key got 201 R104 in 28 ms.

Commit cost, 10 single-row INSERTs each, psql `\timing`, primary and replica in the same Docker VM:

| synchronous_commit | fastest | median | slowest |
|---|---|---|---|
| async (local) | 0.22 ms | 0.26–0.29 ms | 0.56 ms |
| remote_apply | 0.32 ms | 0.38–0.50 ms | 0.79 ms |

remote_apply costs ~1.5× here; across two machines the network round trip and the replay are added to
every commit. At the end the primary is async again (`SHOW synchronous_commit` -> on, `sync_state` -> async).
