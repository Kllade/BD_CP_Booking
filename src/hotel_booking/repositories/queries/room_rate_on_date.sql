SELECT valid_from, nightly_rate
FROM room_rate_on($1, $2::date);
