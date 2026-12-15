WITH nights_in_period AS (
    SELECT room_type_id,
           least(check_out, $3::date) - greatest(check_in, $2::date) AS nights,
           agreed_nightly_rate
    FROM booking_rooms
    WHERE hotel_id = $1 AND cancelled_at IS NULL
      AND check_in < $3::date AND check_out > $2::date
),
by_room_type AS (
    SELECT room_type_id,
           sum(nights) AS booked_nights,
           sum(nights * agreed_nightly_rate) AS total_amount
    FROM nights_in_period
    GROUP BY room_type_id
)
SELECT room_type.id AS room_type_id,
       room_type.name AS room_type,
       sold.booked_nights,
       sold.total_amount,
       rank() OVER (ORDER BY sold.total_amount DESC) AS revenue_rank,
       round(100 * sold.total_amount / sum(sold.total_amount) OVER (), 2) AS share_percent
FROM by_room_type AS sold
JOIN room_types AS room_type ON room_type.id = sold.room_type_id
ORDER BY room_type.id;
