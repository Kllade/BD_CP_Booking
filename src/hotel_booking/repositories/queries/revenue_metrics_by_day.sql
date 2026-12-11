-- ADR и RevPAR по дням периода.
--
-- ADR (average daily rate) — средняя цена проданной ночи.
-- RevPAR (revenue per available room) — выручка на доступный номер.
-- Оба показателя считаются по неотменённым позициям и фонду номеров на дату,
-- поэтому RevPAR учитывает номера, введённые в фонд позже начала периода.
--
-- Многоэтапный расчёт: дни → фонд → проданные ночи → показатели → накопительный
-- итог и сравнение с предыдущим днём через оконные функции.
WITH days AS (
    SELECT $2::date + day_offset AS stay_date
    FROM generate_series(0, $3::date - $2::date - 1) AS series(day_offset)
),
inventory AS (
    SELECT days.stay_date, count(room.id) AS available_rooms
    FROM days
    LEFT JOIN rooms AS room
        ON room.hotel_id = $1
       AND room.commissioned_on <= days.stay_date
       AND (room.decommissioned_on IS NULL OR room.decommissioned_on > days.stay_date)
    GROUP BY days.stay_date
),
sold AS (
    SELECT days.stay_date,
           count(position.room_id) AS sold_rooms,
           COALESCE(sum(position.agreed_nightly_rate), 0.00) AS revenue
    FROM days
    LEFT JOIN booking_rooms AS position
        ON position.hotel_id = $1
       AND position.cancelled_at IS NULL
       AND position.check_in <= days.stay_date
       AND days.stay_date < position.check_out
    GROUP BY days.stay_date
),
daily AS (
    SELECT inventory.stay_date,
           inventory.available_rooms,
           sold.sold_rooms,
           sold.revenue,
           round(sold.revenue / nullif(sold.sold_rooms, 0), 2) AS adr,
           round(sold.revenue / nullif(inventory.available_rooms, 0), 2) AS revpar
    FROM inventory
    JOIN sold USING (stay_date)
)
SELECT daily.stay_date,
       daily.available_rooms,
       daily.sold_rooms,
       daily.revenue,
       daily.adr,
       daily.revpar,
       sum(daily.revenue) OVER (ORDER BY daily.stay_date) AS cumulative_revenue,
       daily.revpar - lag(daily.revpar) OVER (ORDER BY daily.stay_date) AS revpar_change
FROM daily
ORDER BY daily.stay_date;
