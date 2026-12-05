-- P09 Step 6: optimistic version on room_booking_guard. Run in two terminals at the same moment:
--   docker compose exec -T db psql -U hotel -d hotel -v who=Maya < tools/p09/optimistic.sql
--   docker compose exec -T db psql -U hotel -d hotel -v who=Omar < tools/p09/optimistic.sql
-- At most two attempts: a loser that sees UPDATE 0 rows rolls back and starts the whole booking again.
\set QUIET on
\set done 0
\set n 1
SELECT extract(epoch FROM clock_timestamp()) AS t0 \gset
BEGIN;
SELECT version AS seen FROM room_booking_guard WHERE room = 'R7' \gset
SELECT count(*) AS clashes FROM reservations WHERE room = 'R7' AND status = 'Confirmed'
   AND daterange(check_in, check_out, '[)') && daterange('2027-04-01', '2027-04-03', '[)') \gset
\if :clashes
  \echo :who attempt :n: saw version :seen, the room is booked -> Unavailable
  ROLLBACK;
  \set done 1
\else
  SELECT pg_sleep(1);
  WITH u AS (UPDATE room_booking_guard SET version = version + 1 WHERE room = 'R7' AND version = :seen RETURNING 1)
  SELECT count(*) = 1 AS won FROM u \gset
  \if :won
    INSERT INTO reservations VALUES ('R' || nextval('reservation_ids'), :'who', 'x@example.com', 'R7', '2027-04-01', '2027-04-03', 'Confirmed');
    COMMIT;
    \echo :who attempt :n: saw version :seen, UPDATE 1 row -> booked
    \set done 1
  \else
    ROLLBACK;
    \echo :who attempt :n: saw version :seen, UPDATE 0 rows -> ROLLBACK, start again
  \endif
\endif
\if :done
\else
  \set n 2
BEGIN;
SELECT version AS seen FROM room_booking_guard WHERE room = 'R7' \gset
SELECT count(*) AS clashes FROM reservations WHERE room = 'R7' AND status = 'Confirmed'
   AND daterange(check_in, check_out, '[)') && daterange('2027-04-01', '2027-04-03', '[)') \gset
\if :clashes
  \echo :who attempt :n: saw version :seen, the room is booked -> Unavailable
  ROLLBACK;
  \set done 1
\else
  SELECT pg_sleep(1);
  WITH u AS (UPDATE room_booking_guard SET version = version + 1 WHERE room = 'R7' AND version = :seen RETURNING 1)
  SELECT count(*) = 1 AS won FROM u \gset
  \if :won
    INSERT INTO reservations VALUES ('R' || nextval('reservation_ids'), :'who', 'x@example.com', 'R7', '2027-04-01', '2027-04-03', 'Confirmed');
    COMMIT;
    \echo :who attempt :n: saw version :seen, UPDATE 1 row -> booked
    \set done 1
  \else
    ROLLBACK;
    \echo :who attempt :n: saw version :seen, UPDATE 0 rows -> ROLLBACK, start again
  \endif
\endif
\endif
SELECT round((extract(epoch FROM clock_timestamp()) - :t0) * 1000) AS total_ms \gset
\echo :who total :total_ms ms
