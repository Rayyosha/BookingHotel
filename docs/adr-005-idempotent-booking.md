# ADR-005: Idempotent booking with an Idempotency-Key

Status: Accepted, 5 December 2026

## Context
Maya books R7, the booking is saved, but the answer is lost (timeout, dropped connection, a
closed laptop lid). She presses Book again. Since P09 the database refuses an overlapping stay,
so her retry gets 409 Unavailable: her own booking blocks her, and she believes she has none.
Retrying is the right thing for a client to do after a lost answer; it must be made safe.

## Decision
`POST /reservations` takes an optional `Idempotency-Key` header. With it, in one transaction:
1. `INSERT INTO idempotency_keys (key, request_hash)`. The primary key decides who is first;
   a second request with the same key waits for the first transaction to end.
2. The usual booking.
3. Accepted: store the reservation id on the key. Refused: delete the key, so a later attempt may try again.

A duplicate key is the retry signal: the same request_hash (sha256 of guestName|guestEmail|room|
checkIn|checkOut) gets 201 with the stored id, without a second booking or a second email; a
different hash gets 422 IdempotencyKeyReused. Keys are kept for 24 hours. Without the header the
behaviour is exactly P10's. Clients retry with `with_backoff` (hotel_booking/api_retry.py):
exponential ceiling 100 ms → 3200 ms, full jitter, stopped by a deadline.

## Consequences
+ A retry after a lost answer gets the booking it already has (201 R101), also when two copies
  of the request arrive at the same moment (checked on PostgreSQL: both answered R101).
+ The key and the booking commit together: there is no key without its booking, or the other way round.
- One more table, one more write per booking, and rows to delete after 24 hours.
- The client must keep the key until it has an answer; a client that makes a new key for each
  retry gets no protection.
- A refused booking leaves no key, so its retry is booked again from scratch (the room may be free by then).

## Rejected
- "Just check whether the booking already exists" (same guest, room and dates → return it):
  Maya may honestly book the same room and dates twice (for two friends), and two copies of
  the same request that arrive together both see no booking yet, the same check-then-act race
  as P09. Only a unique key claimed in the same transaction tells a retry from a new booking.
- Keys in Redis: a second store means a second commit; the key could survive while the booking
  rolled back, or the reverse.
- Retrying on the server: the server does not know the answer was lost; only the client does.

## Revisit when
Bookings start to span services (payment, P17), so one database transaction no longer covers the
whole booking, or keys must live longer than 24 hours.
