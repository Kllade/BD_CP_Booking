SELECT revenue.month_start,
       revenue.room_type_id,
       room_type.name AS room_type,
       revenue.booked_nights,
       revenue.revenue
FROM monthly_room_type_revenue AS revenue
JOIN room_types AS room_type ON room_type.id = revenue.room_type_id
WHERE revenue.hotel_id = $1
  AND revenue.month_start >= date_trunc('month', $2::date::timestamp)::date
  AND revenue.month_start < $3::date
ORDER BY revenue.month_start, revenue.room_type_id;
