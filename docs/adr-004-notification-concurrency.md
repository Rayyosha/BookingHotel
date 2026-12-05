# ADR-004: Send confirmations from a bounded queue with a worker

Status: Accepted, 5 December 2026

## Context
A booking takes a few milliseconds, but the request took ~1.02 s because the confirmation email
was sent inside it (docs/queue-trace.md). S3: when the email provider is slow or down, every
valid booking must still be saved and answered, and the failures must be counted. The work is
independent per booking, short, I/O-bound (waiting on a provider), and fire-and-forget: the
guest's answer does not depend on it.

## Decision
`QueuedNotificationSender` (Notifications `internal`) wraps the `NotificationSender` contract:
the request only puts a `Confirmation` in a `queue.Queue` with a fixed capacity
(HOTEL_QUEUE_CAPACITY, default 10); HOTEL_WORKERS threads (default 1) send them. When the queue
is full the confirmation is refused at once, counted, and the booking answers 201 with
`notificationFailed: true`. GET /stats shows accepted, rejected, completed and queued.
On Ctrl+C, main.py drains the queue before the process exits.

## Rejected
- Actor: one mailbox per guest or per booking adds identity and state the work does not have;
  each confirmation is one independent message to one provider.
- Reactive pipeline: there is no stream to transform or combine, only single items, and
  backpressure is exactly what the bounded queue already gives.
- Fork–join: it splits one large job and waits for the parts; here nobody waits for the result.
- Structured concurrency: it ties child tasks to the request's scope, so the request would wait
  for (or cancel) the email, which is what we are removing.
- STM: there is no shared in-memory state for several threads to update together; the only
  shared things are the queue and four counters.

## Consequences
+ A booking answers in milliseconds however slow the provider is (6 ms instead of 1.02 s).
+ Memory is bounded: at most `capacity` confirmations wait; a burst is refused and counted, not hidden.
- A process that is killed (kill -9, crash, out of memory, power cut) loses every queued
  confirmation without a trace: the bookings are in PostgreSQL, the emails are not.
- In a burst some guests get no email at all (19 of 30 in the trace); nothing retries them yet.
  The confirmation is also queued before the booking's commit, so a failed commit could still
  produce an email for a booking that does not exist.

## Revisit when
A lost confirmation becomes a real cost (complaints, legal duty to confirm), or more than one app
instance runs: move to a transactional outbox (P17) and a broker (P15) with retries.
