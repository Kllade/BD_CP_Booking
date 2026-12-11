-- Выручка по типам номеров и месяцам из материализованного представления.
-- Тип берётся из снимка в позиции брони, поэтому смена типа номера не
-- переписывает прошлые месяцы.
SELECT revenue.month_start,
       revenue.room_type_id,
       room_type.name AS room_type,
       revenue.booked_nights,
       revenue.revenue
FROM mv_monthly_room_type_revenue AS revenue
JOIN room_types AS room_type ON room_type.id = revenue.room_type_id
WHERE revenue.hotel_id = $1
  AND revenue.month_start >= $2::date
  AND revenue.month_start < $3::date
ORDER BY revenue.month_start, revenue.room_type_id;
