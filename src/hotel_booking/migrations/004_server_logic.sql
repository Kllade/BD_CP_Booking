-- Rules that must hold for every writer live in the database: amounts, rate lookup, the status journal,
-- the refund limit, the sold room type, rate backdating, the audit log and derived statistics.
-- The application keeps request validation, role checks and lock ordering.

-- The only definition of a booking amount: uncancelled positions at the agreed nightly rate.
CREATE FUNCTION booking_total(p_booking_id BIGINT) RETURNS NUMERIC
LANGUAGE sql STABLE AS $$
    SELECT COALESCE(sum(agreed_nightly_rate * (check_out - check_in)), 0.00)
    FROM booking_rooms
    WHERE booking_id = p_booking_id AND cancelled_at IS NULL
$$;

-- The rate version in force on a date: the latest version that started on or before it.
CREATE FUNCTION room_rate_on(p_room_id BIGINT, p_on DATE) RETURNS SETOF room_rates
LANGUAGE sql STABLE ROWS 1 AS $$
    SELECT *
    FROM room_rates
    WHERE room_id = p_room_id AND valid_from <= p_on
    ORDER BY valid_from DESC
    LIMIT 1
$$;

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

-- The status and its journal are written by one mechanism, whoever changes the row.
-- The acting employee comes from the transaction setting app.staff_id.
CREATE FUNCTION record_booking_status() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
    INSERT INTO booking_status_history (booking_id, previous_status, new_status, changed_by)
    VALUES (
        NEW.id,
        CASE WHEN TG_OP = 'UPDATE' THEN OLD.status END,
        NEW.status,
        NULLIF(current_setting('app.staff_id', true), '')::bigint
    );
    RETURN NULL;
END;
$$;

CREATE TRIGGER bookings_status_created AFTER INSERT ON bookings
FOR EACH ROW EXECUTE FUNCTION record_booking_status();

CREATE TRIGGER bookings_status_changed AFTER UPDATE OF status ON bookings
FOR EACH ROW WHEN (OLD.status IS DISTINCT FROM NEW.status) EXECUTE FUNCTION record_booking_status();

-- Refunds may come only from a succeeded payment and never exceed it in total.
-- The payment row lock serializes concurrent refunds against the same payment.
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

-- A position keeps the room type that was sold, so later catalog edits do not rewrite reports.
CREATE FUNCTION snapshot_room_type() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    SELECT room_type_id INTO NEW.room_type_id FROM rooms WHERE id = NEW.room_id;
    RETURN NEW;
END;
$$;

CREATE TRIGGER booking_rooms_room_type BEFORE INSERT ON booking_rooms
FOR EACH ROW EXECUTE FUNCTION snapshot_room_type();

-- Rate history is append-only towards the future: a version cannot start in the past,
-- because past prices were already quoted to guests and stored in booking_rooms.
CREATE FUNCTION reject_backdated_rate() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.valid_from < current_date THEN
        RAISE EXCEPTION 'Rate for room % cannot start in the past: %', NEW.room_id, NEW.valid_from
            USING ERRCODE = 'check_violation', CONSTRAINT = 'room_rates_not_backdated';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER room_rates_not_backdated BEFORE INSERT OR UPDATE OF valid_from ON room_rates
FOR EACH ROW EXECUTE FUNCTION reject_backdated_rate();

-- Row-level audit of money movements and the room catalog. The application role cannot read or write it.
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

CREATE INDEX audit_log_table_idx ON audit_log (table_name, changed_at);

CREATE FUNCTION audit_row_change() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
    INSERT INTO audit_log (table_name, operation, old_row, new_row, db_user, staff_id)
    VALUES (
        TG_TABLE_NAME,
        TG_OP,
        CASE WHEN TG_OP <> 'INSERT' THEN to_jsonb(OLD) END,
        CASE WHEN TG_OP <> 'DELETE' THEN to_jsonb(NEW) END,
        session_user,
        NULLIF(current_setting('app.staff_id', true), '')::bigint
    );
    RETURN NULL;
END;
$$;

CREATE TRIGGER payments_audit AFTER INSERT OR UPDATE OR DELETE ON payments
FOR EACH ROW EXECUTE FUNCTION audit_row_change();
CREATE TRIGGER refunds_audit AFTER INSERT OR UPDATE OR DELETE ON refunds
FOR EACH ROW EXECUTE FUNCTION audit_row_change();
CREATE TRIGGER room_rates_audit AFTER INSERT OR UPDATE OR DELETE ON room_rates
FOR EACH ROW EXECUTE FUNCTION audit_row_change();
CREATE TRIGGER rooms_audit AFTER INSERT OR UPDATE OR DELETE ON rooms
FOR EACH ROW EXECUTE FUNCTION audit_row_change();

-- Sold nights per hotel and date. Source of truth: booking_rooms.
-- Refreshed by the worker every five minutes, so reports built on it may lag by that much.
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

CREATE FUNCTION refresh_hotel_daily_stats() RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
    REFRESH MATERIALIZED VIEW CONCURRENTLY hotel_daily_stats;
END;
$$;

REVOKE EXECUTE ON FUNCTION refresh_hotel_daily_stats() FROM PUBLIC;

-- Batch loading of rate price lists: rows are copied as text into the staging table,
-- then each row is validated and imported on its own, and rejected rows keep the reason.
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

CREATE FUNCTION import_room_rates() RETURNS TABLE (imported_count BIGINT, rejected_count BIGINT)
LANGUAGE plpgsql AS $$
DECLARE
    line room_rate_import%ROWTYPE;
    target_room BIGINT;
    reason TEXT;
BEGIN
    imported_count := 0;
    rejected_count := 0;
    FOR line IN
        SELECT * FROM room_rate_import WHERE imported_at IS NULL AND error IS NULL ORDER BY line_no FOR UPDATE
    LOOP
        reason := NULL;
        BEGIN
            -- A bare ::date cast would read 01.09.2030 by the session DateStyle, so only ISO dates are accepted.
            IF line.valid_from !~ '^\d{4}-\d{2}-\d{2}$' THEN
                RAISE EXCEPTION USING
                    ERRCODE = 'invalid_datetime_format',
                    MESSAGE = 'дата должна быть в формате ГГГГ-ММ-ДД';
            END IF;
            SELECT id INTO STRICT target_room
            FROM rooms
            WHERE hotel_id = line.hotel_id::bigint AND number = btrim(line.room_number);
            INSERT INTO room_rates (room_id, valid_from, nightly_rate)
            VALUES (target_room, line.valid_from::date, line.nightly_rate::numeric(10, 2));
        EXCEPTION
            WHEN no_data_found THEN
                reason := 'Номер не найден';
            WHEN invalid_text_representation OR invalid_datetime_format OR datetime_field_overflow
                OR numeric_value_out_of_range THEN
                reason := 'Неверный формат значения: ' || SQLERRM;
            WHEN not_null_violation THEN
                reason := 'Не заполнено обязательное поле';
            WHEN unique_violation THEN
                reason := 'Версия тарифа с этой датой уже есть';
            WHEN check_violation THEN
                reason := 'Нарушено ограничение: ' || SQLERRM;
        END;
        IF reason IS NULL THEN
            UPDATE room_rate_import SET imported_at = statement_timestamp() WHERE line_no = line.line_no;
            imported_count := imported_count + 1;
        ELSE
            UPDATE room_rate_import SET error = reason WHERE line_no = line.line_no;
            rejected_count := rejected_count + 1;
        END IF;
    END LOOP;
    RETURN NEXT;
END;
$$;

REVOKE EXECUTE ON FUNCTION import_room_rates() FROM PUBLIC;
