BEGIN;

CREATE EXTENSION IF NOT EXISTS btree_gist;

CREATE TYPE booking_status AS ENUM ('pending', 'confirmed', 'checked_in', 'checked_out', 'cancelled');
CREATE TYPE housekeeping_status AS ENUM ('pending', 'in_progress', 'done');
CREATE TYPE staff_role AS ENUM ('administrator', 'housekeeper', 'manager');
CREATE TYPE payment_method AS ENUM ('card', 'cash');
CREATE TYPE payment_status AS ENUM ('pending', 'succeeded', 'failed');
CREATE TYPE refund_status AS ENUM ('pending', 'completed');
CREATE TYPE refund_reason AS ENUM ('room_cancelled', 'booking_cancelled', 'overpayment');

CREATE TABLE hotels (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name TEXT NOT NULL,
    city TEXT NOT NULL
);

CREATE TABLE staff_members (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    hotel_id BIGINT NOT NULL REFERENCES hotels (id),
    full_name TEXT NOT NULL,
    role staff_role NOT NULL,
    hired_at TIMESTAMPTZ NOT NULL DEFAULT statement_timestamp(),
    dismissed_at TIMESTAMPTZ,
    CHECK (dismissed_at >= hired_at)
);

CREATE TABLE room_types (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    capacity SMALLINT NOT NULL CHECK (capacity > 0)
);

CREATE TABLE rooms (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    hotel_id BIGINT NOT NULL REFERENCES hotels (id),
    room_type_id BIGINT NOT NULL REFERENCES room_types (id),
    number TEXT NOT NULL,
    commissioned_on DATE NOT NULL DEFAULT current_date,
    decommissioned_on DATE,
    UNIQUE (hotel_id, number),
    UNIQUE (hotel_id, id),
    CHECK (decommissioned_on IS NULL OR commissioned_on <= decommissioned_on)
);

CREATE TABLE room_rates (
    room_id BIGINT NOT NULL REFERENCES rooms (id),
    valid_from DATE NOT NULL,
    nightly_rate NUMERIC(10, 2) NOT NULL CHECK (nightly_rate > 0 AND nightly_rate <> 'NaN'::numeric),
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT statement_timestamp(),
    PRIMARY KEY (room_id, valid_from)
);

CREATE TABLE guests (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    phone TEXT CHECK (phone ~ '^\+[1-9][0-9]{9,14}$')
);

CREATE TABLE bookings (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    hotel_id BIGINT NOT NULL REFERENCES hotels (id),
    guest_id BIGINT NOT NULL REFERENCES guests (id),
    guest_count INTEGER NOT NULL CHECK (guest_count > 0),
    status booking_status NOT NULL DEFAULT 'pending',
    created_at TIMESTAMPTZ NOT NULL DEFAULT statement_timestamp(),
    UNIQUE (hotel_id, id)
);

CREATE TABLE booking_rooms (
    booking_id BIGINT NOT NULL,
    room_id BIGINT NOT NULL,
    hotel_id BIGINT NOT NULL,
    room_type_id BIGINT NOT NULL REFERENCES room_types (id),
    check_in DATE NOT NULL,
    check_out DATE NOT NULL,
    agreed_nightly_rate NUMERIC(10, 2) NOT NULL CHECK (
        agreed_nightly_rate > 0 AND agreed_nightly_rate <> 'NaN'::numeric
    ),
    cancelled_at TIMESTAMPTZ,
    PRIMARY KEY (booking_id, room_id),
    FOREIGN KEY (hotel_id, booking_id) REFERENCES bookings (hotel_id, id),
    FOREIGN KEY (hotel_id, room_id) REFERENCES rooms (hotel_id, id),
    CHECK (check_in < check_out),
    CONSTRAINT booking_rooms_no_overlap EXCLUDE USING gist (
        room_id WITH =, daterange(check_in, check_out) WITH &&
    ) WHERE (cancelled_at IS NULL)
);

CREATE TABLE payments (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    booking_id BIGINT NOT NULL REFERENCES bookings (id),
    amount NUMERIC(10, 2) NOT NULL CHECK (amount > 0 AND amount <> 'NaN'::numeric),
    method payment_method NOT NULL,
    status payment_status NOT NULL DEFAULT 'pending',
    provider_ref TEXT UNIQUE,
    accepted_by BIGINT REFERENCES staff_members (id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT statement_timestamp(),
    completed_at TIMESTAMPTZ,
    UNIQUE (booking_id, id),
    CHECK ((method = 'card') = (provider_ref IS NOT NULL)),
    CHECK ((method = 'cash') = (accepted_by IS NOT NULL)),
    CHECK (method = 'card' OR status = 'succeeded'),
    CHECK ((status = 'pending') = (completed_at IS NULL)),
    CHECK (completed_at >= created_at)
);

CREATE TABLE refunds (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    booking_id BIGINT NOT NULL,
    payment_id BIGINT NOT NULL,
    room_id BIGINT,
    amount NUMERIC(10, 2) NOT NULL CHECK (amount > 0 AND amount <> 'NaN'::numeric),
    reason refund_reason NOT NULL,
    status refund_status NOT NULL DEFAULT 'pending',
    provider_ref TEXT UNIQUE,
    processed_by BIGINT REFERENCES staff_members (id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT statement_timestamp(),
    completed_at TIMESTAMPTZ,
    FOREIGN KEY (booking_id, payment_id) REFERENCES payments (booking_id, id),
    FOREIGN KEY (booking_id, room_id) REFERENCES booking_rooms (booking_id, room_id),
    CHECK ((reason = 'room_cancelled') = (room_id IS NOT NULL)),
    CHECK ((status = 'completed') = (completed_at IS NOT NULL))
);

CREATE TABLE booking_status_history (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    booking_id BIGINT NOT NULL REFERENCES bookings (id),
    previous_status booking_status,
    new_status booking_status NOT NULL,
    changed_by BIGINT REFERENCES staff_members (id),
    changed_at TIMESTAMPTZ NOT NULL DEFAULT statement_timestamp(),
    UNIQUE (booking_id, new_status),
    CHECK (previous_status <> new_status)
);

CREATE TABLE room_stays (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    booking_id BIGINT NOT NULL,
    room_id BIGINT NOT NULL,
    checked_in_at TIMESTAMPTZ NOT NULL DEFAULT statement_timestamp(),
    checked_out_at TIMESTAMPTZ,
    checked_in_by BIGINT NOT NULL REFERENCES staff_members (id),
    checked_out_by BIGINT REFERENCES staff_members (id),
    FOREIGN KEY (booking_id, room_id) REFERENCES booking_rooms (booking_id, room_id),
    UNIQUE (booking_id, room_id),
    CHECK (checked_out_at > checked_in_at),
    CHECK ((checked_out_at IS NULL) = (checked_out_by IS NULL))
);

CREATE TABLE housekeeping_tasks (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    room_stay_id BIGINT NOT NULL UNIQUE REFERENCES room_stays (id),
    status housekeeping_status NOT NULL DEFAULT 'pending',
    created_at TIMESTAMPTZ NOT NULL DEFAULT statement_timestamp(),
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    assigned_to BIGINT REFERENCES staff_members (id),
    CHECK (started_at >= created_at),
    CHECK (completed_at >= started_at),
    CHECK ((status = 'pending') = (started_at IS NULL)),
    CHECK ((status = 'done') = (completed_at IS NOT NULL)),
    CHECK ((status = 'pending') = (assigned_to IS NULL))
);

CREATE INDEX bookings_hotel_status_idx ON bookings (hotel_id, status, id);
CREATE INDEX booking_rooms_room_check_in_idx ON booking_rooms (room_id, check_in);
CREATE INDEX booking_rooms_hotel_type_idx ON booking_rooms (hotel_id, room_type_id) WHERE cancelled_at IS NULL;
CREATE INDEX rooms_hotel_commissioned_idx ON rooms (hotel_id, commissioned_on);
CREATE INDEX booking_status_history_booking_idx ON booking_status_history (booking_id, id);
CREATE INDEX room_stays_room_idx ON room_stays (room_id);
CREATE INDEX housekeeping_tasks_status_idx ON housekeeping_tasks (status, created_at, id);
CREATE INDEX staff_members_hotel_idx ON staff_members (hotel_id, role, id);
CREATE INDEX payments_booking_idx ON payments (booking_id, id);
CREATE INDEX payments_succeeded_idx ON payments (completed_at) WHERE status = 'succeeded';
CREATE INDEX refunds_booking_idx ON refunds (booking_id, id);
CREATE INDEX refunds_payment_idx ON refunds (payment_id);
CREATE INDEX refunds_pending_idx ON refunds (created_at, id) WHERE status = 'pending';

COMMIT;
