-- The hotel booking app's tables. PostgreSQL runs this file once, when the database is first created
-- (after a change: docker compose down -v && docker compose up -d).
-- Rooms owns the rooms table and Reservations owns the reservations table, so there is no foreign key
-- between them: each module keeps its own data (L03).

-- P09: lets an exclusion constraint compare text (room WITH =) next to a date range.
CREATE EXTENSION IF NOT EXISTS btree_gist;

CREATE TABLE rooms (
    number text PRIMARY KEY,
    type   text NOT NULL
);

CREATE TABLE reservations (
    id          text PRIMARY KEY,   -- R101, R102 ...: a second R101 is refused
    guest_name  text NOT NULL,
    guest_email text NOT NULL,
    room        text NOT NULL,
    check_in    date NOT NULL,
    check_out   date NOT NULL,
    status      text NOT NULL CHECK (status IN ('Confirmed', 'Cancelled')),
    -- sha256 of the guest's access token (the token itself is never stored here). NULL: a row made
    -- before tokens existed, which nobody can open.
    access_token_hash text,
    CHECK (check_out > check_in),
    -- P09: the booking rule, kept by the database itself. Two Confirmed rows for the same room
    -- may not share a night. [) = check-out day is free, so 12-14 and 14-16 do not clash.
    CONSTRAINT reservations_no_overlap EXCLUDE USING gist (
        room WITH =,
        daterange(check_in, check_out, '[)') WITH &&
    ) WHERE (status = 'Confirmed')
);

INSERT INTO rooms (number, type) VALUES ('R7', 'Standard'), ('R8', 'Deluxe');

-- P09 Step 1: reservation ids come from here, not from counting the rows.
-- nextval never returns the same number twice, even to two transactions running at the same moment.
CREATE SEQUENCE reservation_ids START 101;

-- P09 Steps 5-6 (SELECT ... FOR UPDATE and the optimistic version): one guard row per room.
-- Reservations owns it. The chosen fix is the constraint above; this table stays for the experiments.
CREATE TABLE room_booking_guard (
    room    text PRIMARY KEY,
    version integer NOT NULL DEFAULT 0
);
INSERT INTO room_booking_guard (room) VALUES ('R7'), ('R8');

-- P11: one row per Idempotency-Key, claimed in the same transaction as the booking. Reservations owns it.
-- The primary key decides who was first: a second request with the same key waits for the first
-- transaction, then sees its row. Keys are kept for 24 hours.
CREATE TABLE idempotency_keys (
    key            text PRIMARY KEY,
    request_hash   text NOT NULL,
    reservation_id text,
    access_token   text,          -- returned again to a retry with the same key; deleted with the key
    created_at     timestamptz NOT NULL DEFAULT now()
);
-- Every claim deletes the keys older than 24 hours; this index finds them without reading the table.
CREATE INDEX idempotency_keys_created_at ON idempotency_keys (created_at);

-- P12: the replica's slot. The primary keeps the WAL the replica has not yet received
-- (at most max_slot_wal_keep_size, 1 GB), so a replica that was stopped can catch up.
SELECT pg_create_physical_replication_slot('replica');
