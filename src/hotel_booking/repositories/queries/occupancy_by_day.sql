WITH days AS (
    SELECT $2::date + day_offset AS stay_date
    FROM generate_series(0, $3::date - $2::date - 1) AS series(day_offset)
)
SELECT days.stay_date,
       count(DISTINCT room.id) AS total_rooms,
       count(DISTINCT position.room_id) AS booked_rooms,
       round(100.0 * count(DISTINCT position.room_id) / nullif(count(DISTINCT room.id), 0), 2) AS occupancy_percent
FROM days
LEFT JOIN rooms AS room
    ON room.hotel_id = $1
   AND room.commissioned_on <= days.stay_date
   AND (room.decommissioned_on IS NULL OR room.decommissioned_on > days.stay_date)
LEFT JOIN booking_rooms AS position
    ON position.room_id = room.id AND position.cancelled_at IS NULL
   AND position.check_in <= days.stay_date AND days.stay_date < position.check_out
GROUP BY days.stay_date
ORDER BY days.stay_date;
