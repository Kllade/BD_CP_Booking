-- Отказ сотрудника по новой заявке не считаем отменой гостя.
WITH period AS (
    SELECT $2::date::timestamp AT TIME ZONE 'UTC' AS starts_at,
           $3::date::timestamp AT TIME ZONE 'UTC' AS ends_at
)
SELECT guest.id AS guest_id,
       guest.full_name,
       count(*) AS cancellations,
       max(history.changed_at) AS last_cancelled_at
FROM booking_status_history AS history
JOIN bookings AS booking ON booking.id = history.booking_id
JOIN guests AS guest ON guest.id = booking.guest_id
CROSS JOIN period
WHERE booking.hotel_id = $1 AND history.new_status = 'cancelled'
  AND NOT (history.previous_status = 'pending' AND history.changed_by IS NOT NULL)
  AND history.changed_at >= period.starts_at AND history.changed_at < period.ends_at
GROUP BY guest.id
HAVING count(*) >= $4
ORDER BY cancellations DESC, guest.id;
