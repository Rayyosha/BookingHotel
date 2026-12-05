-- P09 Step 5: SELECT ... FOR UPDATE on the room's guard row. Run in two terminals at the same moment:
--   docker compose exec -T db psql -U hotel -d hotel -v who=Maya < tools/p09/for_update.sql
--   docker compose exec -T db psql -U hotel -d hotel -v who=Omar < tools/p09/for_update.sql
-- The second one waits for the lock (about the 1 s slow step), then sees the booking and refuses.
\set QUIET on
\timing on
BEGIN;
SELECT clock_timestamp()::time(3) AS started;
SELECT room FROM room_booking_guard WHERE room = 'R7' FOR UPDATE;
SELECT clock_timestamp()::time(3) AS got_the_lock;
SELECT count(*) AS clashes FROM reservations WHERE room = 'R7' AND status = 'Confirmed'
   AND daterange(check_in, check_out, '[)') && daterange('2027-03-01', '2027-03-03', '[)') \gset
\if :clashes
  \echo :who refused: the room is booked
\else
  SELECT pg_sleep(1);
  INSERT INTO reservations VALUES ('R' || nextval('reservation_ids'), :'who', 'x@example.com', 'R7', '2027-03-01', '2027-03-03', 'Confirmed');
  \echo :who booked
\endif
COMMIT;
