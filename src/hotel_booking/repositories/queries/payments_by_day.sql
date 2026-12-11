WITH days AS (
    SELECT $2::date + day_offset AS event_date
    FROM generate_series(0, $3::date - $2::date - 1) AS series(day_offset)
),
period AS (
    SELECT $2::date::timestamp AT TIME ZONE 'UTC' AS starts_at,
           $3::date::timestamp AT TIME ZONE 'UTC' AS ends_at
),
paid AS (
    SELECT (payment.completed_at AT TIME ZONE 'UTC')::date AS event_date, sum(payment.amount) AS amount
    FROM payments AS payment
    JOIN bookings AS booking ON booking.id = payment.booking_id
    CROSS JOIN period
    WHERE booking.hotel_id = $1 AND payment.status = 'succeeded'
      AND payment.completed_at >= period.starts_at AND payment.completed_at < period.ends_at
    GROUP BY event_date
),
refunded AS (
    SELECT (refund.completed_at AT TIME ZONE 'UTC')::date AS event_date, sum(refund.amount) AS amount
    FROM refunds AS refund
    JOIN bookings AS booking ON booking.id = refund.booking_id
    CROSS JOIN period
    WHERE booking.hotel_id = $1 AND refund.status = 'completed'
      AND refund.completed_at >= period.starts_at AND refund.completed_at < period.ends_at
    GROUP BY event_date
),
daily AS (
    SELECT days.event_date,
           COALESCE(paid.amount, 0.00) AS paid_amount,
           COALESCE(refunded.amount, 0.00) AS refunded_amount,
           COALESCE(paid.amount, 0.00) - COALESCE(refunded.amount, 0.00) AS net_amount
    FROM days
    LEFT JOIN paid USING (event_date)
    LEFT JOIN refunded USING (event_date)
)
SELECT daily.event_date,
       daily.paid_amount,
       daily.refunded_amount,
       daily.net_amount,
       sum(daily.net_amount) OVER (ORDER BY daily.event_date) AS cumulative_net_amount,
       daily.net_amount - lag(daily.net_amount) OVER (ORDER BY daily.event_date) AS net_amount_change
FROM daily
ORDER BY daily.event_date;
