SELECT valid_from, nightly_rate
FROM room_rate_periods
WHERE room_id = $1 AND daterange(valid_from, valid_to) @> $2::date;
