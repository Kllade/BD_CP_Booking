-- Reproducible generated data for an empty, migrated database.
-- Scale is the number of hotels with 25 rooms each and about 3 000 bookings per hotel over
-- two years before and three months after the current date. The default scale 1 gives about 25 000 rows;
-- scale 40 gives about 120 000 bookings for the performance study:
--   PGOPTIONS='-c seed.scale=40' psql -v ON_ERROR_STOP=1 -f sql/seed.sql
BEGIN;

LOCK TABLE hotels, staff_members, room_types, guests IN SHARE ROW EXCLUSIVE MODE;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM hotels)
       OR EXISTS (SELECT 1 FROM staff_members)
       OR EXISTS (SELECT 1 FROM room_types)
       OR EXISTS (SELECT 1 FROM guests) THEN
        RAISE EXCEPTION 'Load seed data into an empty hotel_booking database';
    END IF;
END;
$$;

-- History is generated as it was recorded, so the journal and audit triggers stay off until COMMIT.
ALTER TABLE rooms DISABLE TRIGGER USER;
ALTER TABLE room_rates DISABLE TRIGGER USER;
ALTER TABLE bookings DISABLE TRIGGER USER;
ALTER TABLE booking_rooms DISABLE TRIGGER USER;
ALTER TABLE payments DISABLE TRIGGER USER;
ALTER TABLE refunds DISABLE TRIGGER USER;

CREATE TEMPORARY TABLE seed_settings ON COMMIT DROP AS
SELECT COALESCE(NULLIF(current_setting('seed.scale', true), ''), '1')::integer AS scale,
       25 AS rooms_per_hotel,
       200 AS guests_per_hotel,
       current_date - 730 AS first_day,
       current_date + 90 AS last_day;

SELECT setseed(0.2030);

INSERT INTO room_types (name, capacity) VALUES
    ('Стандарт', 2),
    ('Комфорт', 2),
    ('Семейный', 4),
    ('Люкс', 3);

INSERT INTO hotels (name, city)
SELECT 'Гостиница № ' || n,
       (ARRAY['Казань', 'Москва', 'Санкт-Петербург', 'Сочи', 'Екатеринбург'])[1 + n % 5]
FROM seed_settings, generate_series(1, scale) AS n;

INSERT INTO staff_members (hotel_id, full_name, role, hired_at)
SELECT hotel.id,
       'Сотрудник ' || hotel.id || '-' || n,
       (ARRAY['administrator', 'administrator', 'housekeeper', 'housekeeper', 'housekeeper', 'manager'])[n]
           ::staff_role,
       first_day - 30
FROM hotels AS hotel, seed_settings, generate_series(1, 6) AS n;

INSERT INTO rooms (hotel_id, room_type_id, number, commissioned_on)
SELECT hotel.id,
       room_type.id,
       (100 * (1 + (n - 1) / 10) + (n - 1) % 10 + 1)::text,
       first_day
FROM hotels AS hotel
CROSS JOIN seed_settings
CROSS JOIN generate_series(1, rooms_per_hotel) AS n
JOIN room_types AS room_type ON room_type.name = CASE
    WHEN n % 10 < 5 THEN 'Стандарт'
    WHEN n % 10 < 7 THEN 'Комфорт'
    WHEN n % 10 < 9 THEN 'Семейный'
    ELSE 'Люкс'
END;

-- Two rate versions per room: the opening price list and a raise half a year ago.
INSERT INTO room_rates (room_id, valid_from, nightly_rate, recorded_at)
SELECT room.id,
       version.valid_from,
       round((base.rate * (0.9 + random() * 0.2))::numeric * version.factor, -2),
       version.valid_from - 14
FROM rooms AS room
JOIN room_types AS room_type ON room_type.id = room.room_type_id
CROSS JOIN seed_settings
CROSS JOIN LATERAL (
    SELECT CASE room_type.name
               WHEN 'Стандарт' THEN 3500 WHEN 'Комфорт' THEN 4500 WHEN 'Семейный' THEN 6500 ELSE 9000
           END
) AS base(rate)
CROSS JOIN LATERAL (VALUES (first_day, 1.0), (current_date - 180, 1.08)) AS version(valid_from, factor);

INSERT INTO guests (full_name, email, phone)
SELECT 'Гость ' || n,
       'guest' || n || '@example.org',
       CASE WHEN n % 3 = 0 THEN NULL ELSE '+7900' || lpad(n::text, 7, '0') END
FROM seed_settings, generate_series(1, scale * guests_per_hotel) AS n;

CREATE TEMPORARY TABLE seed_staff ON COMMIT DROP AS
SELECT hotel_id,
       min(id) FILTER (WHERE role = 'administrator') AS administrator_id,
       min(id) FILTER (WHERE role = 'housekeeper') AS housekeeper_id
FROM staff_members
GROUP BY hotel_id;

-- Every room is split into four-day slots; 60% of the slots hold a stay of one to three nights,
-- so generated positions never overlap.
CREATE TEMPORARY TABLE seed_stays ON COMMIT DROP AS
SELECT row_number() OVER (ORDER BY room.id, slot)::bigint AS n,
       room.id AS room_id,
       room.hotel_id,
       room.room_type_id,
       first_day + 4 * slot AS check_in,
       first_day + 4 * slot + 1 + floor(random() * 3)::integer AS check_out,
       1 + floor(random() * scale * guests_per_hotel)::integer AS guest_no,
       random() AS outcome,
       random() AS lead,
       random() AS channel
FROM rooms AS room
CROSS JOIN seed_settings
CROSS JOIN generate_series(0, (last_day - first_day) / 4 - 1) AS slot
WHERE random() < 0.6;

ALTER TABLE seed_stays
    ADD COLUMN status booking_status,
    ADD COLUMN was_confirmed BOOLEAN,
    ADD COLUMN created_at TIMESTAMPTZ,
    ADD COLUMN cancelled_at TIMESTAMPTZ,
    ADD COLUMN nightly_rate NUMERIC(10, 2);

UPDATE seed_stays
SET status = CASE
        WHEN check_out <= current_date THEN CASE WHEN outcome < 0.12 THEN 'cancelled' ELSE 'checked_out' END
        WHEN check_in <= current_date THEN 'checked_in'
        WHEN outcome < 0.10 THEN 'cancelled'
        WHEN outcome < 0.30 THEN 'pending'
        ELSE 'confirmed'
    END::booking_status,
    created_at = (least(check_in - 3 - floor(lead * 60)::integer, current_date - 1) + time '10:00') AT TIME ZONE 'UTC',
    nightly_rate = (SELECT rate.nightly_rate FROM room_rate_on(room_id, check_in) AS rate);

UPDATE seed_stays
SET was_confirmed = status <> 'pending' AND (status <> 'cancelled' OR channel < 0.5),
    cancelled_at = CASE WHEN status = 'cancelled' THEN least(created_at + interval '1 day', statement_timestamp()) END;

INSERT INTO bookings (id, hotel_id, guest_id, guest_count, status, created_at) OVERRIDING SYSTEM VALUE
SELECT stay.n, stay.hotel_id, guest.id, 1 + floor(stay.lead * room_type.capacity)::integer, stay.status, stay.created_at
FROM seed_stays AS stay
JOIN guests AS guest ON guest.email = 'guest' || stay.guest_no || '@example.org'
JOIN room_types AS room_type ON room_type.id = stay.room_type_id;

INSERT INTO booking_rooms
    (booking_id, room_id, room_type_id, hotel_id, check_in, check_out, agreed_nightly_rate, cancelled_at)
SELECT n, room_id, room_type_id, hotel_id, check_in, check_out, nightly_rate, cancelled_at
FROM seed_stays;

INSERT INTO booking_status_history (booking_id, previous_status, new_status, changed_at, changed_by)
SELECT stay.n, change.previous_status, change.new_status, change.changed_at, change.changed_by
FROM seed_stays AS stay
JOIN seed_staff AS staff USING (hotel_id)
CROSS JOIN LATERAL (
    VALUES
        (1, NULL::booking_status, 'pending'::booking_status, stay.created_at, NULL::bigint, TRUE),
        (2, 'pending', 'confirmed', stay.created_at + interval '2 hours', staff.administrator_id, stay.was_confirmed),
        (3, 'confirmed', 'checked_in',
            least((stay.check_in + time '14:00') AT TIME ZONE 'UTC', statement_timestamp()),
            staff.administrator_id, stay.status IN ('checked_in', 'checked_out')),
        (4, 'checked_in', 'checked_out',
            least((stay.check_out + time '11:00') AT TIME ZONE 'UTC', statement_timestamp()),
            staff.administrator_id, stay.status = 'checked_out'),
        (5, CASE WHEN stay.was_confirmed THEN 'confirmed' ELSE 'pending' END::booking_status, 'cancelled',
            stay.cancelled_at, staff.administrator_id, stay.status = 'cancelled')
) AS change(step, previous_status, new_status, changed_at, changed_by, happened)
WHERE change.happened
ORDER BY stay.n, change.step;

INSERT INTO room_stays (id, booking_id, room_id, checked_in_at, checked_out_at, checked_in_by, checked_out_by)
OVERRIDING SYSTEM VALUE
SELECT stay.n, stay.n, stay.room_id,
       least((stay.check_in + time '14:00') AT TIME ZONE 'UTC', statement_timestamp()),
       CASE
           WHEN stay.status = 'checked_out'
               THEN least((stay.check_out + time '11:00') AT TIME ZONE 'UTC', statement_timestamp())
       END,
       staff.administrator_id,
       CASE WHEN stay.status = 'checked_out' THEN staff.administrator_id END
FROM seed_stays AS stay
JOIN seed_staff AS staff USING (hotel_id)
WHERE stay.status IN ('checked_in', 'checked_out');

-- Rooms vacated before yesterday are clean; the latest ones still wait for housekeeping.
INSERT INTO housekeeping_tasks (room_stay_id, status, created_at, started_at, completed_at, assigned_to)
SELECT room_stay.id,
       CASE WHEN early THEN 'done' ELSE 'pending' END::housekeeping_status,
       room_stay.checked_out_at,
       CASE WHEN early THEN room_stay.checked_out_at + interval '30 minutes' END,
       CASE WHEN early THEN room_stay.checked_out_at + interval '75 minutes' END,
       CASE WHEN early THEN staff.housekeeper_id END
FROM room_stays AS room_stay
JOIN rooms AS room ON room.id = room_stay.room_id
JOIN seed_staff AS staff ON staff.hotel_id = room.hotel_id
CROSS JOIN LATERAL (SELECT room_stay.checked_out_at::date < current_date - 1) AS cleaning(early)
WHERE room_stay.checked_out_at IS NOT NULL;

-- Confirmed bookings are paid in full: 70% by card, the rest in cash at the front desk.
INSERT INTO payments (id, booking_id, amount, method, status, provider_ref, accepted_by, created_at, completed_at)
OVERRIDING SYSTEM VALUE
SELECT stay.n, stay.n,
       stay.nightly_rate * (stay.check_out - stay.check_in),
       CASE WHEN stay.channel < 0.7 THEN 'card' ELSE 'cash' END::payment_method,
       'succeeded',
       CASE WHEN stay.channel < 0.7 THEN 'seed-pay-' || stay.n END,
       CASE WHEN stay.channel >= 0.7 THEN staff.administrator_id END,
       stay.created_at + interval '2 hours 10 minutes',
       stay.created_at + interval '2 hours 11 minutes'
FROM seed_stays AS stay
JOIN seed_staff AS staff USING (hotel_id)
WHERE stay.was_confirmed;

-- A paid booking that was cancelled is refunded in full; refunds of the last day are still pending.
INSERT INTO refunds
    (id, booking_id, payment_id, amount, reason, status, provider_ref, processed_by, created_at, completed_at)
OVERRIDING SYSTEM VALUE
SELECT stay.n, stay.n, payment.id, payment.amount, 'booking_cancelled',
       CASE WHEN recent THEN 'pending' ELSE 'completed' END::refund_status,
       CASE WHEN NOT recent AND payment.method = 'card' THEN 'seed-refund-' || stay.n END,
       CASE WHEN NOT recent THEN staff.administrator_id END,
       stay.cancelled_at,
       CASE WHEN NOT recent THEN stay.cancelled_at + interval '1 hour' END
FROM seed_stays AS stay
JOIN payments AS payment ON payment.id = stay.n
JOIN seed_staff AS staff USING (hotel_id)
CROSS JOIN LATERAL (SELECT stay.cancelled_at > statement_timestamp() - interval '1 day') AS refund(recent)
WHERE stay.status = 'cancelled';

SELECT setval(pg_get_serial_sequence('bookings', 'id'), max(id)) FROM bookings;
SELECT setval(pg_get_serial_sequence('room_stays', 'id'), max(id)) FROM room_stays;
SELECT setval(pg_get_serial_sequence('payments', 'id'), max(id)) FROM payments;
SELECT setval(pg_get_serial_sequence('refunds', 'id'), max(id)) FROM refunds;

ALTER TABLE rooms ENABLE TRIGGER USER;
ALTER TABLE room_rates ENABLE TRIGGER USER;
ALTER TABLE bookings ENABLE TRIGGER USER;
ALTER TABLE booking_rooms ENABLE TRIGGER USER;
ALTER TABLE payments ENABLE TRIGGER USER;
ALTER TABLE refunds ENABLE TRIGGER USER;

REFRESH MATERIALIZED VIEW hotel_daily_stats;

COMMIT;

ANALYZE;
