-- 005. Срок проживания, права приложения и лишние индексы

-- 1. Представления для отчётов разворачивают бронь в отдельные ночи.
-- Бронь на тысячи лет остановила бы их пересчёт, поэтому срок ограничен.
ALTER TABLE booking_rooms ADD CONSTRAINT booking_rooms_stay_length CHECK (check_out - check_in <= 90);

-- 2. В одном номере не может быть двух открытых проживаний.
CREATE UNIQUE INDEX room_stays_open_idx ON room_stays (room_id) WHERE checked_out_at IS NULL;

-- 3. Приложение меняет только те столбцы, которые нужны сценариям.
-- Например, исправить сумму проведённого платежа или цену в брони оно не может.
REVOKE UPDATE ON
    staff_members, bookings, booking_rooms, payments, refunds, room_stays, housekeeping_tasks
FROM hotel_app;

GRANT UPDATE (dismissed_at) ON staff_members TO hotel_app;
GRANT UPDATE (status) ON bookings TO hotel_app;
GRANT UPDATE (cancelled_at) ON booking_rooms TO hotel_app;
GRANT UPDATE (status, completed_at) ON payments TO hotel_app;
GRANT UPDATE (status, completed_at, processed_by, provider_ref) ON refunds TO hotel_app;
GRANT UPDATE (checked_out_at, checked_out_by) ON room_stays TO hotel_app;
GRANT UPDATE (status, assigned_to, started_at, completed_at) ON housekeeping_tasks TO hotel_app;

-- 4. Историю брони находит индекс ограничения UNIQUE (booking_id, new_status).
-- Журналы аудита и импорта приложение только пополняет, поиска по ним в сценариях нет.
DROP INDEX booking_status_history_booking_idx, audit_log_table_idx, guest_import_errors_batch_idx;
