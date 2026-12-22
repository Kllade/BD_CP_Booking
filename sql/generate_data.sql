-- Учебный набор для работы с отчётами и сравнения планов PostgreSQL.
-- Одна гостиница: 25 номеров × 125 броней = 3 125 броней.
-- Для исследования: 40 гостиниц × 3 125 = 125 000 броней.
-- Масштаб задаётся перед запуском: SET data.hotels = 40;
-- Запускайте в пустой БД после обеих миграций, отдельно от demo_data.sql.

BEGIN;
SET LOCAL TIME ZONE 'UTC';
LOCK TABLE hotels, staff_members, room_types, guests IN SHARE ROW EXCLUSIVE MODE;

DO $$
BEGIN
    IF EXISTS (SELECT FROM hotels) OR EXISTS (SELECT FROM guests)
       OR EXISTS (SELECT FROM staff_members) OR EXISTS (SELECT FROM room_types) THEN
        RAISE EXCEPTION 'Для генерации нужна пустая база без демонстрационных данных';
    END IF;
END $$;

-- Загружаем уже состоявшиеся события с их исходными датами и историей.
-- На время транзакции отключаем пользовательские триггеры. Ключи, CHECK и EXCLUDE работают.
ALTER TABLE rooms DISABLE TRIGGER USER;
ALTER TABLE room_rates DISABLE TRIGGER USER;
ALTER TABLE bookings DISABLE TRIGGER USER;
ALTER TABLE booking_rooms DISABLE TRIGGER USER;
ALTER TABLE payments DISABLE TRIGGER USER;
ALTER TABLE refunds DISABLE TRIGGER USER;

-- 1. Справочники. generate_series(1, n) даёт целые числа от 1 до n.
CREATE TEMP TABLE parameters (hotels_count integer NOT NULL CHECK (hotels_count > 0)) ON COMMIT DROP;
INSERT INTO parameters VALUES (coalesce(nullif(current_setting('data.hotels', true), '')::integer, 1));

INSERT INTO hotels (name, city)
SELECT 'Гостиница № ' || i, (ARRAY['Казань', 'Москва', 'Сочи', 'Тула', 'Омск'])[1 + (i - 1) % 5]
FROM parameters CROSS JOIN generate_series(1, hotels_count) AS i;

INSERT INTO staff_members (hotel_id, full_name, role, hired_at)
SELECT h.id, 'Сотрудник ' || h.id || '-' || i,
       CASE WHEN i <= 2 THEN 'administrator' WHEN i <= 5 THEN 'housekeeper' ELSE 'manager' END::staff_role,
       current_date - 750
FROM hotels h CROSS JOIN generate_series(1, 6) AS i;

INSERT INTO guests (full_name, email, phone)
SELECT 'Гость ' || i, 'guest' || i || '@example.org',
       CASE WHEN i % 3 <> 0 THEN '+7900' || lpad(i::text, 7, '0') END
FROM parameters CROSS JOIN generate_series(1, 200 * hotels_count) AS i;

INSERT INTO room_types (name, capacity)
VALUES ('Стандарт', 2), ('Комфорт', 2), ('Семейный', 4), ('Люкс', 3);

INSERT INTO rooms (hotel_id, room_type_id, number, commissioned_on)
SELECT h.id, t.id, (100 + i)::text, current_date - 730
FROM hotels h CROSS JOIN generate_series(1, 25) AS i
JOIN room_types t ON t.name = CASE
    WHEN i <= 12 THEN 'Стандарт' WHEN i <= 18 THEN 'Комфорт'
    WHEN i <= 23 THEN 'Семейный' ELSE 'Люкс' END
ORDER BY h.id, i;

-- 2. Сначала действовал базовый тариф, полгода назад цена выросла на 10%.
INSERT INTO room_rates (room_id, valid_from, nightly_rate, recorded_at)
SELECT r.id, current_date - 730,
       CASE t.name WHEN 'Стандарт' THEN 3500 WHEN 'Комфорт' THEN 4500
                   WHEN 'Семейный' THEN 6500 ELSE 9000 END,
       current_date - 744
FROM rooms r JOIN room_types t ON t.id = r.room_type_id;

INSERT INTO room_rates (room_id, valid_from, nightly_rate, recorded_at)
SELECT room_id, current_date - 180, nightly_rate * 1.10, current_date - 194
FROM room_rates;

-- 3. Для каждого номера берём 125 дат заезда с шагом в шесть дней.
-- Проживание длится от одной до трёх ночей, поэтому пересечений нет.
-- Сдвигаем первый заезд для каждой группы из трёх комнат, чтобы распределить заезды по дням.
-- После каждых 200 броней смещаем выбор гостя, иначе отмены всегда доставались бы одним и тем же людям.
CREATE TEMP TABLE reservations ON COMMIT DROP AS
WITH calendar AS (
    SELECT r.id AS room_id, r.hotel_id, r.room_type_id, t.capacity,
           row_number() OVER (ORDER BY r.id, period) AS booking_id,
           current_date - 1 + 6 * period - (r.id / 3 % 6)::integer AS check_in
    FROM rooms r JOIN room_types t ON t.id = r.room_type_id
    CROSS JOIN generate_series(-111, 13) AS period
),
visits AS (
    SELECT *, check_in + 1 + (booking_id % 3)::integer AS check_out,
           least(check_in - 14, current_date - 3) AS created_at
    FROM calendar
)
SELECT v.*, g.id AS guest_id, rate.nightly_rate,
       CASE WHEN booking_id % 10 = 0 THEN 'cancelled'
            WHEN check_out <= current_date THEN 'checked_out'
            WHEN check_in <= current_date THEN 'checked_in'
            WHEN booking_id % 4 = 1 THEN 'pending'
            ELSE 'confirmed' END::booking_status AS status
FROM visits v CROSS JOIN parameters
JOIN guests g ON g.email = 'guest' || (1 + (v.booking_id - 1 + v.booking_id / 200) % (200 * hotels_count)) || '@example.org'
CROSS JOIN LATERAL room_rate_on(v.room_id, v.check_in) rate;

INSERT INTO bookings (id, hotel_id, guest_id, guest_count, status, created_at) OVERRIDING SYSTEM VALUE
SELECT booking_id, hotel_id, guest_id, 1 + booking_id % capacity, status, created_at
FROM reservations;

-- После явного указания ID следующая новая бронь должна получить свободный номер.
SELECT setval(pg_get_serial_sequence('bookings', 'id'), max(id)) FROM bookings;

INSERT INTO booking_rooms
    (booking_id, room_id, room_type_id, hotel_id, check_in, check_out, agreed_nightly_rate, cancelled_at)
SELECT booking_id, room_id, room_type_id, hotel_id, check_in, check_out, nightly_rate,
       CASE WHEN status = 'cancelled' THEN created_at + 2 END
FROM reservations;

-- 4. Первый администратор и первая горничная ведут операции.
-- У остальных сотрудников действий нет. Это контрольный случай для отчёта.
CREATE TEMP TABLE employees ON COMMIT DROP AS
SELECT hotel_id, min(id) FILTER (WHERE role = 'administrator') AS administrator,
       min(id) FILTER (WHERE role = 'housekeeper') AS housekeeper
FROM staff_members GROUP BY hotel_id;

-- Каждая заявка проходит через pending. Остальные события зависят от её состояния.
INSERT INTO booking_status_history (booking_id, previous_status, new_status, changed_at, changed_by)
SELECT booking_id, NULL, 'pending', created_at, NULL FROM reservations;

INSERT INTO booking_status_history (booking_id, previous_status, new_status, changed_at, changed_by)
SELECT booking_id, 'pending', 'confirmed', created_at + 1, administrator
FROM reservations JOIN employees USING (hotel_id) WHERE status <> 'pending';

INSERT INTO booking_status_history (booking_id, previous_status, new_status, changed_at, changed_by)
SELECT booking_id, 'confirmed', 'cancelled', created_at + 2, administrator
FROM reservations JOIN employees USING (hotel_id) WHERE status = 'cancelled';

-- 5. По фактическим заездам записываем проживание и соответствующие события.
INSERT INTO room_stays (booking_id, room_id, checked_in_at, checked_out_at, checked_in_by, checked_out_by)
SELECT booking_id, room_id, least(check_in + time '14:00', localtimestamp),
       CASE WHEN status = 'checked_out' THEN least(check_out + time '11:00', localtimestamp) END,
       administrator, CASE WHEN status = 'checked_out' THEN administrator END
FROM reservations JOIN employees USING (hotel_id) WHERE status IN ('checked_in', 'checked_out');

INSERT INTO booking_status_history (booking_id, previous_status, new_status, changed_at, changed_by)
SELECT booking_id, 'confirmed', 'checked_in', checked_in_at, checked_in_by FROM room_stays;

INSERT INTO booking_status_history (booking_id, previous_status, new_status, changed_at, changed_by)
SELECT booking_id, 'checked_in', 'checked_out', checked_out_at, checked_out_by
FROM room_stays WHERE checked_out_at IS NOT NULL;

-- Сегодняшние выезды ждут уборки. По более ранним уборка завершена.
INSERT INTO housekeeping_tasks (room_stay_id, status, created_at, started_at, completed_at, assigned_to)
SELECT s.id, CASE WHEN s.checked_out_at::date < current_date THEN 'done' ELSE 'pending' END::housekeeping_status,
       s.checked_out_at,
       CASE WHEN s.checked_out_at::date < current_date THEN s.checked_out_at + interval '30 minutes' END,
       CASE WHEN s.checked_out_at::date < current_date THEN s.checked_out_at + interval '75 minutes' END,
       CASE WHEN s.checked_out_at::date < current_date THEN e.housekeeper END
FROM room_stays s JOIN rooms r ON r.id = s.room_id JOIN employees e USING (hotel_id)
WHERE s.checked_out_at IS NOT NULL;

-- 6. После подтверждения гость оплачивает все ночи. Каждая третья оплата наличная.
INSERT INTO payments (booking_id, amount, method, status, provider_ref, accepted_by, created_at, completed_at)
SELECT booking_id, nightly_rate * (check_out - check_in),
       CASE WHEN booking_id % 3 = 0 THEN 'cash' ELSE 'card' END::payment_method,
       'succeeded', CASE WHEN booking_id % 3 <> 0 THEN 'card-' || booking_id END,
       CASE WHEN booking_id % 3 = 0 THEN administrator END,
       created_at + interval '25 hours', created_at + interval '25 hours 1 minute'
FROM reservations JOIN employees USING (hotel_id) WHERE status <> 'pending';

-- При отмене оформляем полный возврат. Более ранние возвраты уже проведены.
INSERT INTO refunds (booking_id, payment_id, amount, reason, status, provider_ref, processed_by, created_at, completed_at)
SELECT p.booking_id, p.id, p.amount, 'booking_cancelled',
       CASE WHEN cancelled_at::date < current_date - 1 THEN 'completed' ELSE 'pending' END::refund_status,
       CASE WHEN cancelled_at::date < current_date - 1 AND p.method = 'card' THEN 'refund-' || p.id END,
       CASE WHEN cancelled_at::date < current_date - 1 THEN administrator END, cancelled_at,
       CASE WHEN cancelled_at::date < current_date - 1 THEN cancelled_at + interval '1 hour' END
FROM payments p JOIN booking_rooms b USING (booking_id) JOIN employees e USING (hotel_id)
WHERE cancelled_at IS NOT NULL;

-- 7. Возвращаем штатную обработку новых операций и пересчитываем отчёт.
ALTER TABLE rooms ENABLE TRIGGER USER;
ALTER TABLE room_rates ENABLE TRIGGER USER;
ALTER TABLE bookings ENABLE TRIGGER USER;
ALTER TABLE booking_rooms ENABLE TRIGGER USER;
ALTER TABLE payments ENABLE TRIGGER USER;
ALTER TABLE refunds ENABLE TRIGGER USER;
REFRESH MATERIALIZED VIEW hotel_daily_stats;
COMMIT;

ANALYZE;
SELECT status, count(*) AS bookings FROM bookings GROUP BY status ORDER BY status;
