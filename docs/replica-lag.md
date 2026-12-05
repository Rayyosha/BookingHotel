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
