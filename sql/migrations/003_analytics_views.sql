-- 003: представления и материализованное представление для аналитики.
--
-- Обычные VIEW не хранят результат и всегда считаются по первичным данным.
-- MATERIALIZED VIEW хранит снимок и требует явного обновления, поэтому для него
-- ведётся журнал derived_refresh_log: источник истины, способ обновления и
-- фактическая задержка видны в одном месте (методичка, п. 3.6).

BEGIN;

-- Сводка по брони: сумма неотменённых позиций. Раньше эта формула была
-- продублирована в repositories/bookings.py и в booking_balance.sql.
CREATE VIEW v_booking_summary AS
SELECT booking.id,
       booking.guest_id,
       booking.hotel_id,
       booking.guest_count,
       booking.status,
       booking.created_at,
       COALESCE((
           SELECT sum(position.agreed_nightly_rate * (position.check_out - position.check_in))
           FROM booking_rooms AS position
           WHERE position.booking_id = booking.id AND position.cancelled_at IS NULL
       ), 0.00) AS total_amount
FROM bookings AS booking;

-- Периоды действия тарифа: valid_to вычисляется как начало следующей версии.
CREATE VIEW v_room_rate_periods AS
SELECT room_id,
       valid_from,
       LEAD(valid_from) OVER (PARTITION BY room_id ORDER BY valid_from) AS valid_to,
       nightly_rate,
       recorded_at
FROM room_rates;

-- Выручка по типам номеров и месяцам. Тип берётся из снимка в позиции брони,
-- поэтому смена типа номера не переписывает прошлые месяцы (дефект Д2).
CREATE MATERIALIZED VIEW mv_monthly_room_type_revenue AS
WITH nights AS (
    SELECT position.hotel_id,
           position.room_type_id,
           night::date AS stay_date,
           position.agreed_nightly_rate
    FROM booking_rooms AS position
    CROSS JOIN LATERAL generate_series(
        position.check_in::timestamp,
        (position.check_out - 1)::timestamp,
        interval '1 day'
    ) AS night
    WHERE position.cancelled_at IS NULL
)
SELECT nights.hotel_id,
       nights.room_type_id,
       date_trunc('month', nights.stay_date)::date AS month_start,
       count(*) AS booked_nights,
       sum(nights.agreed_nightly_rate) AS revenue
FROM nights
GROUP BY nights.hotel_id, nights.room_type_id, month_start;

-- Уникальный индекс обязателен для REFRESH MATERIALIZED VIEW CONCURRENTLY.
CREATE UNIQUE INDEX mv_monthly_room_type_revenue_pk
    ON mv_monthly_room_type_revenue (hotel_id, room_type_id, month_start);

CREATE TABLE derived_refresh_log (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    object_name TEXT NOT NULL,
    refreshed_at TIMESTAMPTZ NOT NULL DEFAULT statement_timestamp(),
    duration_ms NUMERIC(12, 2) NOT NULL CHECK (duration_ms >= 0),
    row_count BIGINT NOT NULL CHECK (row_count >= 0),
    triggered_by TEXT NOT NULL
);

CREATE INDEX derived_refresh_log_object_idx ON derived_refresh_log (object_name, refreshed_at DESC);

COMMIT;
