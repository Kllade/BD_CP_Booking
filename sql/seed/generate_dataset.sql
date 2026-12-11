-- Воспроизводимый генератор операционных данных.
--
-- Объём задаётся параметром scale: 1 — около 1 000 строк для демонстрации,
-- 10 — не менее 100 000 строк для исследования производительности.
-- Даты отсчитываются от current_date, поэтому набор не устаревает.
-- setseed делает выборку повторяемой между запусками.
--
-- Запуск:
--   psql -v ON_ERROR_STOP=1 -v scale=1 -f sql/seed/generate_dataset.sql
--   psql -v ON_ERROR_STOP=1 -v scale=10 -f sql/seed/generate_dataset.sql

\set ON_ERROR_STOP on

BEGIN;

SELECT setseed(0.42);

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM bookings) THEN
        RAISE EXCEPTION 'Load the generated dataset into a database without bookings';
    END IF;
END;
$$;

-- Справочники: 2 гостиницы, 4 типа номеров, 20 номеров, 8 сотрудников.
INSERT INTO hotels (name, city)
SELECT 'Гостиница ' || n, (ARRAY['Казань', 'Москва'])[1 + (n % 2)]
FROM generate_series(1, 2) AS n;

INSERT INTO room_types (name, capacity)
SELECT 'Категория ' || n, 1 + n
FROM generate_series(1, 4) AS n;

INSERT INTO rooms (hotel_id, room_type_id, number, commissioned_on)
SELECT hotel.id,
       1 + (room.n % 4),
       lpad(room.n::text, 3, '0'),
       current_date - 400
FROM generate_series(1, 20) AS room(n)
JOIN hotels AS hotel ON hotel.id = 1 + (room.n % 2);

INSERT INTO staff_members (hotel_id, full_name, role)
SELECT hotel.id,
       'Сотрудник ' || hotel.id || '-' || slot,
       (ARRAY['administrator', 'housekeeper', 'manager'])[1 + (slot - 1) % 3]::staff_role
FROM hotels AS hotel, generate_series(1, 3) AS slot;

INSERT INTO room_rates (room_id, valid_from, nightly_rate)
SELECT room.id, current_date - 400, 3000 + (room.id % 5) * 500
FROM rooms AS room;

-- Гости: 1 000 при scale = 1, 10 000 при scale = 10.
INSERT INTO guests (full_name, email, phone)
SELECT 'Гость ' || n,
       'guest-' || n || '@example.org',
       CASE WHEN n % 3 = 0 THEN NULL ELSE '+7900' || lpad(n::text, 7, '0') END
FROM generate_series(1, 1000 * :scale) AS n;

-- Брони: 2 000 при scale = 1, 20 000 при scale = 10 (не менее 100 000 строк суммарно).
-- Каждая бронь занимает один номер на 3 ночи; слоты разнесены по времени,
-- поэтому интервалы одного номера не пересекаются.
INSERT INTO bookings (hotel_id, guest_id, guest_count, status, created_at)
SELECT room.hotel_id,
       1 + ((n - 1) % (1000 * :scale)),
       1 + (n % 3),
       (ARRAY['pending', 'confirmed', 'checked_in', 'checked_out', 'cancelled'])[1 + (n % 5)]::booking_status,
       current_date - 200 + ((n - 1) / 20) * 3
FROM generate_series(1, 2000 * :scale) AS n
JOIN rooms AS room ON room.id = 1 + ((n - 1) % 20);

INSERT INTO booking_rooms
    (booking_id, room_id, hotel_id, room_type_id, check_in, check_out, agreed_nightly_rate, cancelled_at)
SELECT booking.id,
       room.id,
       booking.hotel_id,
       room.room_type_id,
       (booking.created_at AT TIME ZONE 'UTC')::date + 1,
       (booking.created_at AT TIME ZONE 'UTC')::date + 4,
       3000 + (room.id % 5) * 500,
       CASE WHEN booking.status = 'cancelled' THEN booking.created_at + interval '1 day' END
FROM bookings AS booking
JOIN rooms AS room ON room.id = 1 + ((booking.id - 1) % 20);

INSERT INTO booking_status_history (booking_id, previous_status, new_status, changed_by, changed_at)
SELECT booking.id,
       NULL,
       'pending',
       NULL,
       booking.created_at
FROM bookings AS booking;

INSERT INTO booking_status_history (booking_id, previous_status, new_status, changed_by, changed_at)
SELECT booking.id,
       'pending',
       booking.status,
       administrator.id,
       booking.created_at + interval '2 hours'
FROM bookings AS booking
JOIN staff_members AS administrator
    ON administrator.hotel_id = booking.hotel_id AND administrator.role = 'administrator'
WHERE booking.status <> 'pending';

-- Проживание и уборка для завершённых броней.
INSERT INTO room_stays (booking_id, room_id, checked_in_at, checked_out_at, checked_in_by, checked_out_by)
SELECT booking.id,
       position.room_id,
       position.check_in::timestamp AT TIME ZONE 'UTC',
       position.check_out::timestamp AT TIME ZONE 'UTC',
       administrator.id,
       administrator.id
FROM bookings AS booking
JOIN booking_rooms AS position ON position.booking_id = booking.id
JOIN staff_members AS administrator
    ON administrator.hotel_id = booking.hotel_id AND administrator.role = 'administrator'
WHERE booking.status = 'checked_out';

INSERT INTO housekeeping_tasks (room_stay_id, status, created_at, started_at, completed_at, assigned_to)
SELECT stay.id,
       'done',
       stay.checked_out_at,
       stay.checked_out_at + interval '15 minutes',
       stay.checked_out_at + interval '45 minutes',
       housekeeper.id
FROM room_stays AS stay
JOIN bookings AS booking ON booking.id = stay.booking_id
JOIN staff_members AS housekeeper
    ON housekeeper.hotel_id = booking.hotel_id AND housekeeper.role = 'housekeeper';

-- Платежи: по одному на бронь, кроме новых заявок.
INSERT INTO payments (booking_id, amount, method, status, provider_ref, accepted_by, created_at, completed_at)
SELECT booking.id,
       position.agreed_nightly_rate * (position.check_out - position.check_in),
       CASE WHEN booking.id % 2 = 0 THEN 'card' ELSE 'cash' END::payment_method,
       CASE WHEN booking.status = 'pending' AND booking.id % 2 = 0 THEN 'pending' ELSE 'succeeded' END::payment_status,
       CASE WHEN booking.id % 2 = 0 THEN 'seed-payment-' || booking.id END,
       CASE WHEN booking.id % 2 = 1 THEN administrator.id END,
       booking.created_at + interval '1 hour',
       CASE
           WHEN booking.status = 'pending' AND booking.id % 2 = 0 THEN NULL
           ELSE booking.created_at + interval '1 hour'
       END
FROM bookings AS booking
JOIN booking_rooms AS position ON position.booking_id = booking.id
JOIN staff_members AS administrator
    ON administrator.hotel_id = booking.hotel_id AND administrator.role = 'administrator';

-- Возвраты по отменённым броням.
INSERT INTO refunds
    (booking_id, payment_id, room_id, amount, reason, status, provider_ref, processed_by, created_at, completed_at)
SELECT booking.id,
       payment.id,
       NULL,
       payment.amount,
       'booking_cancelled',
       'completed',
       CASE WHEN payment.method = 'card' THEN 'seed-refund-' || booking.id END,
       administrator.id,
       booking.created_at + interval '3 hours',
       booking.created_at + interval '4 hours'
FROM bookings AS booking
JOIN payments AS payment ON payment.booking_id = booking.id
JOIN staff_members AS administrator
    ON administrator.hotel_id = booking.hotel_id AND administrator.role = 'administrator'
WHERE booking.status = 'cancelled';

COMMIT;

ANALYZE;
