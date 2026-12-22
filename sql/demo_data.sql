-- Контрольный пример для Swagger и тестов. Выполняется после 002 на пустой базе.
-- Две гостиницы в Казани. В отеле № 1 свободен номер 102 (id = 2) с 15 по 17 июля 2030.
-- Для проверки отчётов на тысячах записей используйте generate_data.sql в другой базе.
BEGIN;

LOCK TABLE hotels, staff_members, room_types, guests IN SHARE ROW EXCLUSIVE MODE;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM hotels)
       OR EXISTS (SELECT 1 FROM staff_members)
       OR EXISTS (SELECT 1 FROM room_types)
       OR EXISTS (SELECT 1 FROM guests) THEN
        RAISE EXCEPTION 'Для демонстрации нужна пустая база';
    END IF;
END;
$$;

-- История уже приведена ниже. На время загрузки отключаем пользовательские триггеры.
ALTER TABLE rooms DISABLE TRIGGER USER;
ALTER TABLE room_rates DISABLE TRIGGER USER;
ALTER TABLE bookings DISABLE TRIGGER USER;
ALTER TABLE booking_rooms DISABLE TRIGGER USER;
ALTER TABLE payments DISABLE TRIGGER USER;
ALTER TABLE refunds DISABLE TRIGGER USER;

INSERT INTO hotels (id, name, city) OVERRIDING SYSTEM VALUE VALUES
    (1, 'Волга', 'Казань'),
    (2, 'Гостиный двор', 'Казань');

INSERT INTO staff_members (id, hotel_id, full_name, role, dismissed_at) OVERRIDING SYSTEM VALUE VALUES
    (1, 1, 'Ольга Смирнова', 'administrator', NULL),
    (2, 1, 'Пётр Котов', 'housekeeper', NULL),
    (3, 1, 'Елена Жукова', 'manager', NULL),
    (4, 1, 'Нина Морозова', 'housekeeper', statement_timestamp()),
    (5, 2, 'Сергей Лебедев', 'administrator', NULL);

INSERT INTO room_types (id, name, capacity) OVERRIDING SYSTEM VALUE VALUES
    (1, 'Стандарт', 2),
    (2, 'Семейный', 4);

INSERT INTO rooms (id, hotel_id, room_type_id, number, commissioned_on) OVERRIDING SYSTEM VALUE VALUES
    (1, 1, 1, '101', '2030-07-01'),
    (2, 1, 1, '102', '2030-07-01'),
    (3, 1, 2, '201', '2030-07-01'),
    (4, 2, 1, '101', '2030-07-01');

INSERT INTO room_rates (room_id, valid_from, nightly_rate, recorded_at) VALUES
    (1, '2030-07-01', 3500.00, '2030-06-15 10:00+00'),
    (2, '2030-07-01', 3500.00, '2030-06-15 10:00+00'),
    (2, '2030-07-15', 4200.00, '2030-07-10 10:00+00'),
    (3, '2030-07-01', 6100.00, '2030-06-15 10:00+00'),
    (4, '2030-07-01', 3800.00, '2030-06-15 10:00+00');

INSERT INTO guests (id, full_name, email, phone) OVERRIDING SYSTEM VALUE VALUES
    (1, 'Анна Волкова', 'anna@example.org', '+79001234501'),
    (2, 'Иван Орлов', 'ivan@example.org', '+79001234502'),
    (3, 'Мария Белова', 'maria@example.org', NULL);

INSERT INTO bookings (id, hotel_id, guest_id, guest_count, status, created_at) OVERRIDING SYSTEM VALUE VALUES
    (1, 1, 2, 2, 'checked_out', '2030-07-12 08:00+00'),
    (2, 1, 3, 3, 'confirmed', '2030-07-14 08:00+00'),
    (3, 1, 3, 1, 'cancelled', '2030-07-14 09:00+00'),
    (4, 2, 2, 2, 'pending', '2030-07-14 10:00+00');

INSERT INTO booking_rooms
    (booking_id, room_id, room_type_id, hotel_id, check_in, check_out, agreed_nightly_rate, cancelled_at)
VALUES
    (1, 1, 1, 1, '2030-07-13', '2030-07-16', 3500.00, NULL),
    (2, 3, 2, 1, '2030-07-15', '2030-07-17', 6100.00, NULL),
    (3, 2, 1, 1, '2030-07-14', '2030-07-17', 3500.00, '2030-07-15 07:00+00'),
    (4, 4, 1, 2, '2030-07-14', '2030-07-16', 3800.00, NULL);

INSERT INTO booking_status_history (booking_id, previous_status, new_status, changed_at, changed_by) VALUES
    (1, NULL, 'pending', '2030-07-12 08:00+00', NULL),
    (1, 'pending', 'confirmed', '2030-07-12 09:00+00', 1),
    (1, 'confirmed', 'checked_in', '2030-07-13 13:00+00', 1),
    (1, 'checked_in', 'checked_out', '2030-07-16 08:00+00', 1),
    (2, NULL, 'pending', '2030-07-14 08:00+00', NULL),
    (2, 'pending', 'confirmed', '2030-07-14 11:00+00', 1),
    (3, NULL, 'pending', '2030-07-14 09:00+00', NULL),
    (3, 'pending', 'cancelled', '2030-07-15 07:00+00', NULL),
    (4, NULL, 'pending', '2030-07-14 10:00+00', NULL);

INSERT INTO room_stays (id, booking_id, room_id, checked_in_at, checked_out_at, checked_in_by, checked_out_by)
OVERRIDING SYSTEM VALUE VALUES
    (1, 1, 1, '2030-07-13 13:00+00', '2030-07-16 08:00+00', 1, 1);

INSERT INTO housekeeping_tasks (room_stay_id, status, created_at, started_at, completed_at, assigned_to) VALUES
    (1, 'done', '2030-07-16 08:00+00', '2030-07-16 08:15+00', '2030-07-16 08:45+00', 2);

INSERT INTO payments (id, booking_id, amount, method, status, provider_ref, accepted_by, created_at, completed_at)
OVERRIDING SYSTEM VALUE VALUES
    (1, 1, 10500.00, 'card', 'succeeded', 'demo-pay-0001', NULL, '2030-07-12 09:05+00', '2030-07-12 09:06+00'),
    (2, 2, 5000.00, 'cash', 'succeeded', NULL, 1, '2030-07-14 11:30+00', '2030-07-14 11:30+00'),
    (3, 3, 3500.00, 'card', 'succeeded', 'demo-pay-0003', NULL, '2030-07-14 09:05+00', '2030-07-14 09:06+00'),
    (4, 4, 7600.00, 'card', 'pending', 'demo-pay-0004', NULL, '2030-07-14 10:05+00', NULL);

INSERT INTO refunds
    (id, booking_id, payment_id, room_id, amount, reason, status, provider_ref, processed_by, created_at, completed_at)
OVERRIDING SYSTEM VALUE VALUES
    (1, 3, 3, NULL, 3500.00, 'booking_cancelled', 'completed', 'demo-refund-0001', 1,
     '2030-07-15 07:00+00', '2030-07-15 10:00+00');

ALTER TABLE hotels ALTER COLUMN id RESTART WITH 3;
ALTER TABLE room_types ALTER COLUMN id RESTART WITH 3;
ALTER TABLE rooms ALTER COLUMN id RESTART WITH 5;
ALTER TABLE guests ALTER COLUMN id RESTART WITH 4;
ALTER TABLE bookings ALTER COLUMN id RESTART WITH 5;
ALTER TABLE room_stays ALTER COLUMN id RESTART WITH 2;
ALTER TABLE staff_members ALTER COLUMN id RESTART WITH 6;
ALTER TABLE payments ALTER COLUMN id RESTART WITH 5;
ALTER TABLE refunds ALTER COLUMN id RESTART WITH 2;

ALTER TABLE rooms ENABLE TRIGGER USER;
ALTER TABLE room_rates ENABLE TRIGGER USER;
ALTER TABLE bookings ENABLE TRIGGER USER;
ALTER TABLE booking_rooms ENABLE TRIGGER USER;
ALTER TABLE payments ENABLE TRIGGER USER;
ALTER TABLE refunds ENABLE TRIGGER USER;

REFRESH MATERIALIZED VIEW hotel_daily_stats;

COMMIT;
