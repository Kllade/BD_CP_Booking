SELECT valid_from,
       valid_to,
       nightly_rate,
       recorded_at
FROM v_room_rate_periods
WHERE room_id = $1
ORDER BY valid_from;
