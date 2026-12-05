# Queue trace: confirmations off the request path (P10)

Measured on my Mac (Python 3.13, PostgreSQL 18 and Redis 8 in Docker), HOTEL_EMAIL_SECONDS=1,
one worker. Bookings with `curl -w "%{time_total}"` and `python tools/burst.py`.

## Before (email inside the request)
| Booking | Answer | Time |
|---|---|---|
| 1 | 201 | 1.034 s |
| 2 | 201 | 1.017 s |
| 3 | 201 | 1.021 s |

The booking itself takes a few milliseconds; the guest waits ~1.02 s for the email provider.

## Queued, one booking at a time (capacity 10)
| Booking | Answer | Time |
|---|---|---|
| 1 | 201 | 18.9 ms (first request after start) |
| 2 | 201 | 6.3 ms |
| 3 | 201 | 6.6 ms |

## Unbounded (HOTEL_QUEUE_CAPACITY=10000), burst of 30
```
30 bookings in 0.12 s: 30 x 201
Per booking: fastest 3.1 ms ... slowest 21.4 ms; notificationFailed: 0
GET /stats right after: {"accepted":30,"rejected":0,"completed":0,"queued":29}
```
Fast, but 29 confirmations wait in memory, and nothing stops the number from growing: a long
provider outage at peak would fill memory, and every one of them is lost if the process dies.

## Bounded (HOTEL_QUEUE_CAPACITY=10), burst of 30
```
30 bookings in 0.16 s: 30 x 201
Per booking: fastest 3.4 ms ... slowest 25.2 ms; notificationFailed: 19
GET /stats right after: {"accepted":11,"rejected":19,"completed":0,"queued":10}
GET /stats 12 s later:  {"accepted":11,"rejected":19,"completed":11,"queued":0}
```
- All 30 bookings are 201: only the confirmation is refused (`notificationFailed: true`), the booking stays (R6, S3).
- accepted + rejected = 11 + 19 = 30; queued = 10 ≤ capacity.
- accepted − completed − queued = 11 − 0 − 10 = 1: the one email the worker is sending (0 .. workers).
- 11 emails × 1 s ≈ 11 s later: accepted = completed, queued = 0.

## Shutdown
Ctrl+C right after the bounded burst (10 queued, 1 being sent):
```
INFO:     Shutting down
Shutting down: draining 10 queued confirmation(s)...
Drained: accepted 11, completed 11, rejected 19, queued 0
```
The process exited 11.1 s after Ctrl+C: uvicorn stopped taking requests, then the drain sent
every confirmation it had accepted. While draining, new confirmations are refused and counted.

## What is still lost
`kill -9` right after the same burst: no "Shutting down" line, no "Drained" line. 30 bookings are
Confirmed in PostgreSQL, but the 11 accepted confirmations were only in the process's memory and
are gone, with no trace of which guests never got one. The same happens on a crash, an
out-of-memory kill or a power cut. The drain protects only a polite stop. The fix is to write the
confirmation to the database in the booking's own transaction (transactional outbox, P17).

## After P12: a drain with a limit, and failures in the log
A provider that never answers used to keep Ctrl+C waiting forever. Now the drain waits at most
HOTEL_DRAIN_SECONDS (default 30) and says what it leaves. HOTEL_EMAIL_SECONDS=1, HOTEL_DRAIN_SECONDS=3,
Ctrl+C right after the bounded burst:
```
Shutting down: draining 10 queued confirmation(s)...
WARNING:     hotel_booking.notifications: Drain gave up after 3.0 s: 8 confirmation(s) never sent
Drained: accepted 11, completed 3, rejected 19, queued 7
Not sent: 8 confirmation(s) (HOTEL_DRAIN_SECONDS ran out)
```
Every rejected or failed confirmation is now a WARNING line with its reservation id and email
(R6: the failure is recorded; 19 lines for the burst above). GET /stats keeps its four P10 counters.

