WITH days AS (
    SELECT $2::date + day_offset AS stay_date
    FROM generate_series(-6, $3::date - $2::date - 1) AS series(day_offset)
),
inventory AS (
    SELECT days.stay_date, count(room.id) AS rooms_in_service
    FROM days
    LEFT JOIN rooms AS room
        ON room.hotel_id = $1 AND room.commissioned_on <= days.stay_date
       AND (room.decommissioned_on IS NULL OR room.decommissioned_on > days.stay_date)
    GROUP BY days.stay_date
),
daily AS (
    SELECT inventory.stay_date,
           inventory.rooms_in_service,
           COALESCE(stats.rooms_sold, 0) AS rooms_sold,
           COALESCE(stats.room_revenue, 0.00) AS room_revenue
    FROM inventory
    LEFT JOIN hotel_daily_stats AS stats ON stats.hotel_id = $1 AND stats.stay_date = inventory.stay_date
),
indicators AS (
    SELECT *,
           room_revenue / nullif(rooms_in_service, 0) AS revpar,
           avg(room_revenue / nullif(rooms_in_service, 0))
               OVER (ORDER BY stay_date ROWS BETWEEN 6 PRECEDING AND CURRENT ROW) AS revpar_7d
    FROM daily
)
SELECT stay_date,
       rooms_in_service,
       rooms_sold,
       room_revenue,
       round(100.0 * rooms_sold / nullif(rooms_in_service, 0), 2) AS occupancy_percent,
       round(room_revenue / nullif(rooms_sold, 0), 2) AS average_daily_rate,
       round(revpar, 2) AS revenue_per_available_room,
       round(revpar_7d, 2) AS revenue_per_available_room_7d,
       (SELECT refreshed_at FROM hotel_daily_stats LIMIT 1) AS refreshed_at
FROM indicators
WHERE stay_date >= $2::date
ORDER BY stay_date;
