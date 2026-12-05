# ADR-006: Reads from an asynchronous replica, with read-your-writes

Status: Accepted, 5 December 2026

## Context
Every search that misses the cache and every reservation page asks the primary, which must also
take every booking. A streaming replica (PostgreSQL 18, asynchronous, slot `replica`) can answer
reads, but it is behind: 28.6 MB behind right after a burst, and `replay_lag` does not show it
(docs/replica-lag.md). With every read on the replica, Maya booked R101 and her own reservation
page answered 404 (`Hotel-Read-From: replica`).

## Decision
- Every write goes to the primary.
- Reads that may be a little old go to the replica: a search that missed the Redis cache, and the
  reservation page (`GET /reservations/{id}`) of someone who has not just written.
- Reads that may not be old go to the primary: for 5 s after a write (cookie
  `hotel-wrote-at=<ms>; Max-Age=5; HttpOnly; SameSite=lax`) the same client reads from the primary,
  so a guest sees her own booking or cancellation. The booking rule itself never reads the replica:
  it runs inside the write, on the primary, with the P09 constraint.
- If the replica cannot answer, the read goes to the primary. The primary stays asynchronous.
- `Hotel-Read-From: primary|replica` says which database answered.

## Consequences
+ The primary is left with the writes and the reads of guests who just wrote; the replica can be
  stopped, rebuilt or lost without stopping a single booking (measured: 201 in 7.4 ms with it stopped).
+ Commits do not wait for the replica (async ~0.26 ms vs remote_apply ~0.4–0.5 ms on one machine; more
  across a network), and a stopped replica cannot hang them (with remote_apply it did: COMMIT waited in SyncRep).
- The 5 s window is a guess, not a guarantee: a replica more than 5 s behind shows the guest her
  booking for 5 s and then hides it again (seen live with replay paused). Other guests may see a room
  as free for a moment; booking it still gets 409, because the rule is on the primary.
- A search answered by a stale replica would be copied into Redis for up to 30 s. Since the
  hardening after P12, every booking or cancel also notes in Redis when it changed availability
  (`availability:changed-at`, 5 s), and for those 5 s every cache-miss search reads the primary;
  measured with replay paused: the next search by another guest answered R8 only, from the primary,
  and that is what was cached. A replica more than 5 s behind can still be cached (the same 5 s window as above).
- The cookie is per browser: Maya on her phone after booking on her laptop reads from the replica.

## Rejected
- Synchronous replication (`remote_apply`) for every commit: every booking pays for the replica's
  round trip and replay, and a stopped replica hangs every COMMIT (measured: 10 s, no answer).
- Waiting on the replica until it reaches the write's LSN: exact, but each read may wait, and it needs
  the LSN carried from the write to the read; worth it if 5 s turns out to be too short.
- Every read on the primary: correct, but the replica would be a cold spare that takes no load.

## Revisit when
`bytes_behind` regularly stays above zero for more than a second or two (then the 5 s window lies more
often), guests use several devices for one booking, or the primary still cannot keep up with writes alone.
