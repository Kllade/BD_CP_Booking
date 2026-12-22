-- Сравнение трёх запросов и двух вставок без восьми дополнительных индексов и с ними.
-- Запускать в отдельной БД после generate_data.sql с data.hotels = 40.
-- ROLLBACK восстановит индексы и строки, но значения последовательностей будут израсходованы.
\set ON_ERROR_STOP on
\set hotel_id 7
\set guest_id 4242
\pset pager off

DO $$
BEGIN
    IF (SELECT count(*) FROM bookings) < 100000 THEN
        RAISE EXCEPTION 'Сначала загрузите набор не менее 100 000 броней в отдельную БД';
    END IF;
END $$;

-- 1. Брони гостя, стоимость ночей по типам номеров и активность персонала.
PREPARE guest_bookings(bigint, bigint, booking_status, integer, integer) AS
SELECT booking.id, booking.guest_id, booking.hotel_id, booking.guest_count, booking.status, booking.created_at,
       booking.total_amount
FROM booking_summary AS booking
WHERE ($1::bigint IS NULL OR booking.guest_id = $1)
  AND ($2::bigint IS NULL OR booking.hotel_id = $2)
  AND ($3::booking_status IS NULL OR booking.status = $3)
ORDER BY booking.id DESC
LIMIT $4 OFFSET $5;

PREPARE booking_value(bigint, date, date) AS
WITH nights_in_period AS (
    SELECT room_type_id,
           least(check_out, $3::date) - greatest(check_in, $2::date) AS nights,
           agreed_nightly_rate
    FROM booking_rooms
    WHERE hotel_id = $1 AND cancelled_at IS NULL
      AND check_in < $3::date AND check_out > $2::date
),
by_room_type AS (
    SELECT room_type_id,
           sum(nights) AS booked_nights,
           sum(nights * agreed_nightly_rate) AS total_amount
    FROM nights_in_period
    GROUP BY room_type_id
)
SELECT room_type.id AS room_type_id,
       room_type.name AS room_type,
       sold.booked_nights,
       sold.total_amount,
       rank() OVER (ORDER BY sold.total_amount DESC) AS revenue_rank,
       round(100 * sold.total_amount / sum(sold.total_amount) OVER (), 2) AS share_percent
FROM by_room_type AS sold
JOIN room_types AS room_type ON room_type.id = sold.room_type_id
ORDER BY room_type.id;

PREPARE staff_activity(bigint, date, date) AS
WITH period AS (
    SELECT $2::date::timestamp AT TIME ZONE 'UTC' AS starts_at,
           $3::date::timestamp AT TIME ZONE 'UTC' AS ends_at
)
SELECT employee.id AS staff_id, employee.full_name, employee.role,
       (
           SELECT count(*) FROM booking_status_history
           WHERE changed_by = employee.id AND changed_at >= period.starts_at AND changed_at < period.ends_at
       ) AS status_changes,
       (
           SELECT count(*) FROM room_stays
           WHERE checked_in_by = employee.id AND checked_in_at >= period.starts_at AND checked_in_at < period.ends_at
       ) AS check_ins,
       (
           SELECT count(*) FROM room_stays
           WHERE checked_out_by = employee.id AND checked_out_at >= period.starts_at AND checked_out_at < period.ends_at
       ) AS check_outs,
       (
           SELECT count(*) FROM housekeeping_tasks
           WHERE assigned_to = employee.id AND completed_at >= period.starts_at AND completed_at < period.ends_at
       ) AS cleanings_completed,
       (
           SELECT count(*) FROM payments
           WHERE accepted_by = employee.id AND method = 'cash' AND status = 'succeeded'
             AND completed_at >= period.starts_at AND completed_at < period.ends_at
       ) AS cash_payments,
       (
           SELECT count(*) FROM refunds
           WHERE processed_by = employee.id AND status = 'completed'
             AND completed_at >= period.starts_at AND completed_at < period.ends_at
       ) AS refunds_completed
FROM staff_members AS employee
CROSS JOIN period
WHERE employee.hotel_id = $1
ORDER BY employee.id;

-- 2. Стоимость записи 10 000 броней с одной позицией в каждой.
PREPARE insert_bookings AS
INSERT INTO bookings (hotel_id, guest_id, guest_count)
SELECT room.hotel_id, 1 + i % 8000, 1
FROM generate_series(0, 9999) AS i
JOIN rooms AS room ON room.id = 1 + i % 1000
ORDER BY i;

-- Номера выбираем по кругу внутри гостиницы. Через 25 броней сдвигаем даты на четыре дня.
PREPARE insert_positions AS
INSERT INTO booking_rooms (booking_id, room_id, room_type_id, hotel_id, check_in, check_out, agreed_nightly_rate)
SELECT booking.id, room.id, room.room_type_id, booking.hotel_id,
       current_date + 200 + 4 * (booking.k / 25), current_date + 202 + 4 * (booking.k / 25), 5000
FROM (
    SELECT id, hotel_id, (row_number() OVER (PARTITION BY hotel_id ORDER BY id) - 1)::integer AS k
    FROM (SELECT id, hotel_id FROM bookings ORDER BY id DESC LIMIT 10000) AS latest
) AS booking
JOIN (
    SELECT id, hotel_id, room_type_id, (row_number() OVER (PARTITION BY hotel_id ORDER BY id) - 1)::integer AS r
    FROM rooms
) AS room ON room.hotel_id = booking.hotel_id AND room.r = booking.k % 25;

\echo '=== Без восьми дополнительных индексов ==='
BEGIN;
DROP INDEX bookings_guest_idx, booking_rooms_hotel_check_out_idx, booking_status_history_staff_idx,
    room_stays_checked_in_by_idx, room_stays_checked_out_by_idx, housekeeping_tasks_assigned_idx,
    payments_cash_by_staff_idx, refunds_completed_by_staff_idx;
EXECUTE guest_bookings(:guest_id, NULL, NULL, 100, 0);
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF) EXECUTE guest_bookings(:guest_id, NULL, NULL, 100, 0);
EXECUTE booking_value(:hotel_id, current_date - 30, current_date);
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF) EXECUTE booking_value(:hotel_id, current_date - 30, current_date);
EXECUTE staff_activity(:hotel_id, current_date - 30, current_date);
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF) EXECUTE staff_activity(:hotel_id, current_date - 30, current_date);
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF, TIMING OFF) EXECUTE insert_bookings;
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF, TIMING OFF) EXECUTE insert_positions;
ROLLBACK;

\echo '=== С восемью дополнительными индексами ==='
BEGIN;
EXECUTE guest_bookings(:guest_id, NULL, NULL, 100, 0);
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF) EXECUTE guest_bookings(:guest_id, NULL, NULL, 100, 0);
EXECUTE booking_value(:hotel_id, current_date - 30, current_date);
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF) EXECUTE booking_value(:hotel_id, current_date - 30, current_date);
EXECUTE staff_activity(:hotel_id, current_date - 30, current_date);
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF) EXECUTE staff_activity(:hotel_id, current_date - 30, current_date);
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF, TIMING OFF) EXECUTE insert_bookings;
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF, TIMING OFF) EXECUTE insert_positions;
ROLLBACK;
