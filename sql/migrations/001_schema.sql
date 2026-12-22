CREATE EXTENSION IF NOT EXISTS btree_gist;

CREATE TYPE booking_status AS ENUM ('pending', 'confirmed', 'checked_in', 'checked_out', 'cancelled');
CREATE TYPE housekeeping_status AS ENUM ('pending', 'in_progress', 'done');
CREATE TYPE staff_role AS ENUM ('administrator', 'housekeeper', 'manager');
CREATE TYPE payment_method AS ENUM ('card', 'cash');
CREATE TYPE payment_status AS ENUM ('pending', 'succeeded', 'failed');
CREATE TYPE refund_status AS ENUM ('pending', 'completed');
CREATE TYPE refund_reason AS ENUM ('room_cancelled', 'booking_cancelled', 'overpayment');

-- 2. Справочники. Номер уникален внутри отеля, тариф действует с указанной даты.
CREATE TABLE hotels (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name TEXT NOT NULL,
    city TEXT NOT NULL
);

CREATE TABLE staff_members (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    hotel_id BIGINT NOT NULL REFERENCES hotels (id) ON DELETE RESTRICT,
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
    hotel_id BIGINT NOT NULL REFERENCES hotels (id) ON DELETE RESTRICT,
    room_type_id BIGINT NOT NULL REFERENCES room_types (id) ON DELETE RESTRICT,
    number TEXT NOT NULL,
    decommissioned_on DATE,
    UNIQUE (hotel_id, number),
    UNIQUE (hotel_id, id)
);

CREATE TABLE room_rates (
    room_id BIGINT NOT NULL REFERENCES rooms (id) ON DELETE CASCADE,
    valid_from DATE NOT NULL,
    nightly_rate NUMERIC(10, 2) NOT NULL CHECK (nightly_rate > 0 AND nightly_rate <> 'NaN'::numeric),
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT statement_timestamp(),
    CONSTRAINT room_rates_not_backdated CHECK (valid_from >= (recorded_at AT TIME ZONE 'UTC')::date),
    PRIMARY KEY (room_id, valid_from)
);

CREATE TABLE guests (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    phone TEXT CHECK (phone ~ '^\+[1-9][0-9]{9,14}$')
);

-- 3. Бронирование. Оба внешних ключа позиции используют один hotel_id.
-- День выезда свободен. Пересечение проверяется только у неотменённых позиций.
CREATE TABLE bookings (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    hotel_id BIGINT NOT NULL REFERENCES hotels (id) ON DELETE RESTRICT,
    guest_id BIGINT NOT NULL REFERENCES guests (id) ON DELETE RESTRICT,
    guest_count INTEGER NOT NULL CHECK (guest_count > 0),
    status booking_status NOT NULL DEFAULT 'pending',
    created_at TIMESTAMPTZ NOT NULL DEFAULT statement_timestamp(),
    UNIQUE (hotel_id, id)
);

CREATE TABLE booking_rooms (
    booking_id BIGINT NOT NULL,
    room_id BIGINT NOT NULL,
    hotel_id BIGINT NOT NULL,
    check_in DATE NOT NULL,
    check_out DATE NOT NULL,
    agreed_nightly_rate NUMERIC(10, 2) NOT NULL CHECK (
        agreed_nightly_rate > 0 AND agreed_nightly_rate <> 'NaN'::numeric
    ),
    cancelled_at TIMESTAMPTZ,
    PRIMARY KEY (booking_id, room_id),
    FOREIGN KEY (hotel_id, booking_id) REFERENCES bookings (hotel_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (hotel_id, room_id) REFERENCES rooms (hotel_id, id) ON DELETE RESTRICT,
    CHECK (check_in < check_out),
    CONSTRAINT booking_rooms_stay_length CHECK (check_out - check_in <= 90),
    CONSTRAINT booking_rooms_no_overlap EXCLUDE USING gist (
        room_id WITH =, daterange(check_in, check_out) WITH &&
    ) WHERE (cancelled_at IS NULL)
);

-- 4. Оплата и возвраты. Возврат по отдельному номеру относится к той же брони, что и платёж.
CREATE TABLE payments (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    booking_id BIGINT NOT NULL REFERENCES bookings (id) ON DELETE RESTRICT,
    amount NUMERIC(10, 2) NOT NULL CHECK (amount > 0 AND amount <> 'NaN'::numeric),
    method payment_method NOT NULL,
    status payment_status NOT NULL DEFAULT 'pending',
    provider_ref TEXT UNIQUE,
    accepted_by BIGINT REFERENCES staff_members (id) ON DELETE RESTRICT,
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
    processed_by BIGINT REFERENCES staff_members (id) ON DELETE RESTRICT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT statement_timestamp(),
    completed_at TIMESTAMPTZ,
    FOREIGN KEY (booking_id, payment_id) REFERENCES payments (booking_id, id) ON DELETE RESTRICT,
    FOREIGN KEY (booking_id, room_id) REFERENCES booking_rooms (booking_id, room_id) ON DELETE RESTRICT,
    CHECK ((reason = 'room_cancelled') = (room_id IS NOT NULL)),
    CHECK ((status = 'completed') = (completed_at IS NOT NULL)),
    CHECK ((status = 'completed') = (processed_by IS NOT NULL)),
    CHECK (status = 'completed' OR provider_ref IS NULL),
    CHECK (completed_at >= created_at)
);

-- 5. Журнал, проживание и уборка. На позицию допускается одно проживание.
CREATE TABLE booking_status_history (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    booking_id BIGINT NOT NULL REFERENCES bookings (id) ON DELETE RESTRICT,
    previous_status booking_status,
    new_status booking_status NOT NULL,
    changed_by BIGINT REFERENCES staff_members (id) ON DELETE RESTRICT,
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
    checked_in_by BIGINT NOT NULL REFERENCES staff_members (id) ON DELETE RESTRICT,
    checked_out_by BIGINT REFERENCES staff_members (id) ON DELETE RESTRICT,
    FOREIGN KEY (booking_id, room_id) REFERENCES booking_rooms (booking_id, room_id) ON DELETE RESTRICT,
    UNIQUE (booking_id, room_id),
    CHECK (checked_out_at > checked_in_at),
    CHECK ((checked_out_at IS NULL) = (checked_out_by IS NULL))
);

CREATE TABLE housekeeping_tasks (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    room_stay_id BIGINT NOT NULL UNIQUE REFERENCES room_stays (id) ON DELETE RESTRICT,
    status housekeeping_status NOT NULL DEFAULT 'pending',
    created_at TIMESTAMPTZ NOT NULL DEFAULT statement_timestamp(),
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    assigned_to BIGINT REFERENCES staff_members (id) ON DELETE RESTRICT,
    CHECK (started_at >= created_at),
    CHECK (completed_at >= started_at),
    CHECK ((status = 'pending') = (started_at IS NULL)),
    CHECK ((status = 'done') = (completed_at IS NOT NULL)),
    CHECK ((status = 'pending') = (assigned_to IS NULL))
);

-- 6. Индексы
CREATE INDEX bookings_hotel_status_idx ON bookings (hotel_id, status, id);
CREATE INDEX booking_rooms_room_check_in_idx ON booking_rooms (room_id, check_in);
CREATE INDEX room_stays_room_idx ON room_stays (room_id);
-- В номере может быть только одно открытое проживание.
CREATE UNIQUE INDEX room_stays_open_idx ON room_stays (room_id) WHERE checked_out_at IS NULL;
CREATE INDEX housekeeping_tasks_status_idx ON housekeeping_tasks (status, created_at, id);
CREATE INDEX staff_members_hotel_idx ON staff_members (hotel_id, role, id);
CREATE INDEX payments_succeeded_idx ON payments (completed_at) WHERE status = 'succeeded';
CREATE INDEX refunds_booking_idx ON refunds (booking_id, id);
CREATE INDEX refunds_payment_idx ON refunds (payment_id);
CREATE INDEX refunds_pending_idx ON refunds (created_at, id) WHERE status = 'pending';

CREATE INDEX bookings_guest_idx ON bookings (guest_id, id);

CREATE INDEX booking_rooms_hotel_check_out_idx ON booking_rooms (hotel_id, check_out) WHERE cancelled_at IS NULL;

CREATE INDEX booking_status_history_staff_idx ON booking_status_history (changed_by, changed_at);
CREATE INDEX room_stays_checked_in_by_idx ON room_stays (checked_in_by, checked_in_at);
CREATE INDEX room_stays_checked_out_by_idx ON room_stays (checked_out_by, checked_out_at);
CREATE INDEX housekeeping_tasks_assigned_idx ON housekeeping_tasks (assigned_to, completed_at);
CREATE INDEX payments_cash_by_staff_idx ON payments (accepted_by, completed_at)
    WHERE method = 'cash' AND status = 'succeeded';
CREATE INDEX refunds_completed_by_staff_idx ON refunds (processed_by, completed_at) WHERE status = 'completed';

-- 7. Функция расчёта стоимости брони
CREATE FUNCTION booking_total(p_booking_id BIGINT) RETURNS NUMERIC
LANGUAGE sql STABLE AS $$
    SELECT COALESCE(sum(agreed_nightly_rate * (check_out - check_in)), 0.00)
    FROM booking_rooms
    WHERE booking_id = p_booking_id AND cancelled_at IS NULL
$$;

-- 8. Два обычных представления и одно материализованное
CREATE VIEW booking_summary AS
SELECT id, guest_id, hotel_id, guest_count, status, created_at, booking_total(id) AS total_amount
FROM bookings;

CREATE VIEW room_rate_periods AS
SELECT room_id,
       valid_from,
       lead(valid_from) OVER (PARTITION BY room_id ORDER BY valid_from) AS valid_to,
       nightly_rate,
       recorded_at
FROM room_rates;

-- Продажи по дням. Воркер обновляет результат каждые пять минут.
CREATE MATERIALIZED VIEW hotel_daily_stats AS
SELECT position.hotel_id,
       position.check_in + night.day_offset AS stay_date,
       count(*) AS rooms_sold,
       sum(position.agreed_nightly_rate) AS room_revenue,
       statement_timestamp() AS refreshed_at
FROM booking_rooms AS position
CROSS JOIN LATERAL generate_series(0, position.check_out - position.check_in - 1) AS night(day_offset)
WHERE position.cancelled_at IS NULL
GROUP BY position.hotel_id, stay_date;

CREATE UNIQUE INDEX hotel_daily_stats_key ON hotel_daily_stats (hotel_id, stay_date);

CREATE PROCEDURE refresh_hotel_daily_stats()
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
    REFRESH MATERIALIZED VIEW CONCURRENTLY hotel_daily_stats;
END;
$$;

REVOKE EXECUTE ON PROCEDURE refresh_hotel_daily_stats() FROM PUBLIC;

-- 9. Триггер возврата. Блокируем платёж до проверки общей суммы возвратов.
CREATE FUNCTION check_refund_within_payment() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    payment payments%ROWTYPE;
    refunded NUMERIC;
BEGIN
    SELECT * INTO payment FROM payments WHERE id = NEW.payment_id FOR UPDATE;
    IF NOT FOUND THEN
        RETURN NEW;
    END IF;
    IF payment.status <> 'succeeded' THEN
        RAISE EXCEPTION 'Payment % has not succeeded and cannot be refunded', payment.id
            USING ERRCODE = 'check_violation', CONSTRAINT = 'refunds_succeeded_payment';
    END IF;
    SELECT COALESCE(sum(amount), 0.00) INTO refunded
    FROM refunds
    WHERE payment_id = NEW.payment_id AND id <> NEW.id;
    IF refunded + NEW.amount > payment.amount THEN
        RAISE EXCEPTION 'Refunds for payment % exceed its amount %', payment.id, payment.amount
            USING ERRCODE = 'check_violation', CONSTRAINT = 'refunds_within_payment';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER refunds_within_payment BEFORE INSERT OR UPDATE OF payment_id, amount ON refunds
FOR EACH ROW EXECUTE FUNCTION check_refund_within_payment();

-- 10. Общий аудит броней и платежей. Для брони дополнительно ведём историю статусов.
CREATE TABLE audit_log (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    table_name TEXT NOT NULL,
    operation TEXT NOT NULL CHECK (operation IN ('INSERT', 'UPDATE', 'DELETE')),
    old_row JSONB,
    new_row JSONB,
    changed_at TIMESTAMPTZ NOT NULL DEFAULT statement_timestamp(),
    db_user TEXT NOT NULL,
    staff_id BIGINT,
    CHECK ((operation = 'INSERT') = (old_row IS NULL)),
    CHECK ((operation = 'DELETE') = (new_row IS NULL))
);

CREATE FUNCTION audit_row_change() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    employee_id BIGINT := NULLIF(current_setting('app.staff_id', true), '')::bigint;
BEGIN
    INSERT INTO audit_log (table_name, operation, old_row, new_row, db_user, staff_id)
    VALUES (TG_TABLE_NAME, TG_OP, to_jsonb(OLD), to_jsonb(NEW), session_user, employee_id);

    IF TG_TABLE_NAME = 'bookings' AND TG_OP <> 'DELETE' THEN
        IF OLD.status IS DISTINCT FROM NEW.status THEN
            INSERT INTO booking_status_history (booking_id, previous_status, new_status, changed_by)
            VALUES (NEW.id, OLD.status, NEW.status, employee_id);
        END IF;
    END IF;
    RETURN NULL;
END;
$$;

REVOKE EXECUTE ON FUNCTION audit_row_change() FROM PUBLIC;

CREATE TRIGGER bookings_audit AFTER INSERT OR UPDATE OR DELETE ON bookings
FOR EACH ROW EXECUTE FUNCTION audit_row_change();

CREATE TRIGGER payments_audit AFTER INSERT OR UPDATE OR DELETE ON payments
FOR EACH ROW EXECUTE FUNCTION audit_row_change();

-- 11. Входные строки CSV для sql/import_room_rates.sql
CREATE TABLE room_rate_import (
    line_no BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    hotel_id TEXT,
    room_number TEXT,
    valid_from TEXT,
    nightly_rate TEXT,
    loaded_at TIMESTAMPTZ NOT NULL DEFAULT statement_timestamp(),
    imported_at TIMESTAMPTZ,
    error TEXT,
    CHECK (imported_at IS NULL OR error IS NULL)
);

-- 12. Права приложения. Вход и пароль роли настраиваются отдельно через psql
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'hotel_app') THEN
        CREATE ROLE hotel_app NOLOGIN;
    END IF;
END;
$$;

ALTER ROLE hotel_app SET statement_timeout = '10s';

GRANT USAGE ON SCHEMA public TO hotel_app;

GRANT SELECT ON
    hotels, staff_members, room_types, rooms, room_rates, guests, bookings, booking_rooms,
    payments, refunds, booking_status_history, room_stays, housekeeping_tasks,
    booking_summary, room_rate_periods, hotel_daily_stats
TO hotel_app;

GRANT INSERT ON
    hotels, staff_members, room_types, rooms, guests, bookings, booking_rooms,
    payments, refunds, room_stays, housekeeping_tasks
TO hotel_app;
GRANT INSERT (room_id, valid_from, nightly_rate) ON room_rates TO hotel_app;

-- Справочники меняются целиком, в остальных таблицах — только нужные столбцы.
-- Например, сумму платежа и цену в брони приложение изменить не может.
GRANT UPDATE ON hotels, room_types, rooms, guests TO hotel_app;
GRANT UPDATE (dismissed_at) ON staff_members TO hotel_app;
GRANT UPDATE (status) ON bookings TO hotel_app;
GRANT UPDATE (cancelled_at) ON booking_rooms TO hotel_app;
GRANT UPDATE (status, completed_at) ON payments TO hotel_app;
GRANT UPDATE (status, completed_at, processed_by, provider_ref) ON refunds TO hotel_app;
GRANT UPDATE (checked_out_at, checked_out_by) ON room_stays TO hotel_app;
GRANT UPDATE (status, assigned_to, started_at, completed_at) ON housekeeping_tasks TO hotel_app;

-- Удалять можно только записи справочников без зависимых операций.
GRANT DELETE ON room_types, rooms, guests TO hotel_app;

GRANT EXECUTE ON PROCEDURE refresh_hotel_daily_stats() TO hotel_app;
