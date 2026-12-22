-- 003. Выручка по типам номеров и месяцам
-- Снимок обновляют воркер (раз в 15 минут) и ручной запрос через API. Каждое обновление попадает в журнал.

-- 1. Разворачиваем позиции в ночи: одна бронь может захватить два месяца.
-- Тип берём из позиции, поэтому смена типа номера не меняет прошлые месяцы.
CREATE MATERIALIZED VIEW monthly_room_type_revenue AS
WITH nights AS (
    SELECT position.hotel_id,
           position.room_type_id,
           position.check_in + night.day_offset AS stay_date,
           position.agreed_nightly_rate
    FROM booking_rooms AS position
    CROSS JOIN LATERAL generate_series(0, position.check_out - position.check_in - 1) AS night(day_offset)
    WHERE position.cancelled_at IS NULL
)
SELECT hotel_id,
       room_type_id,
       date_trunc('month', stay_date::timestamp)::date AS month_start,
       count(*) AS booked_nights,
       sum(agreed_nightly_rate) AS revenue
FROM nights
GROUP BY hotel_id, room_type_id, month_start;

CREATE UNIQUE INDEX monthly_room_type_revenue_key ON monthly_room_type_revenue (hotel_id, room_type_id, month_start);

-- 2. Журнал показывает, насколько свежий снимок и сколько занимает его пересчёт.
CREATE TABLE derived_refresh_log (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    object_name TEXT NOT NULL,
    refreshed_at TIMESTAMPTZ NOT NULL,
    duration_ms NUMERIC(12, 2) NOT NULL CHECK (duration_ms >= 0),
    row_count BIGINT NOT NULL CHECK (row_count >= 0),
    triggered_by TEXT NOT NULL
);

CREATE INDEX derived_refresh_log_object_idx ON derived_refresh_log (object_name, refreshed_at DESC);

-- 3. Обновлять представление может только владелец, поэтому приложение вызывает функцию.
-- Снимок и запись в журнале появляются вместе или не появляются совсем.
CREATE FUNCTION refresh_monthly_revenue(p_triggered_by TEXT) RETURNS derived_refresh_log
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    started_at TIMESTAMPTZ := clock_timestamp();
    refresh derived_refresh_log%ROWTYPE;
BEGIN
    REFRESH MATERIALIZED VIEW CONCURRENTLY monthly_room_type_revenue;
    INSERT INTO derived_refresh_log (object_name, refreshed_at, duration_ms, row_count, triggered_by)
    SELECT 'monthly_room_type_revenue',
           clock_timestamp(),
           extract(epoch FROM clock_timestamp() - started_at) * 1000,
           count(*),
           p_triggered_by
    FROM monthly_room_type_revenue
    RETURNING * INTO refresh;
    RETURN refresh;
END;
$$;

REVOKE EXECUTE ON FUNCTION refresh_monthly_revenue(TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION refresh_monthly_revenue(TEXT) TO hotel_app;
GRANT SELECT ON monthly_room_type_revenue, derived_refresh_log TO hotel_app;
