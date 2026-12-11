-- Загрузка и выручка по типам номеров за период с ранжированием.
--
-- HAVING отбирает категории, которые продавались в периоде: типы без единой
-- проданной ночи в отчёт не попадают. RANK() упорядочивает категории по
-- выручке, а доля считается от общей выручки гостиницы за период.
WITH nights AS (
    SELECT position.room_type_id,
           least(position.check_out, $3::date) - greatest(position.check_in, $2::date) AS nights,
           position.agreed_nightly_rate
    FROM booking_rooms AS position
    WHERE position.hotel_id = $1
      AND position.cancelled_at IS NULL
      AND position.check_in < $3::date
      AND position.check_out > $2::date
),
by_type AS (
    SELECT room_type_id,
           sum(nights) AS booked_nights,
           sum(nights * agreed_nightly_rate) AS revenue
    FROM nights
    GROUP BY room_type_id
    HAVING sum(nights) > 0
),
ranked AS (
    SELECT by_type.room_type_id,
           room_type.name AS room_type,
           by_type.booked_nights,
           by_type.revenue,
           rank() OVER (ORDER BY by_type.revenue DESC) AS revenue_rank,
           round(100.0 * by_type.revenue / sum(by_type.revenue) OVER (), 2) AS revenue_share_percent
    FROM by_type
    JOIN room_types AS room_type ON room_type.id = by_type.room_type_id
)
SELECT room_type_id,
       room_type,
       booked_nights,
       revenue,
       revenue_rank,
       revenue_share_percent
FROM ranked
ORDER BY revenue_rank, room_type_id;
