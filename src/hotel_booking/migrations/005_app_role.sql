-- The API and the worker connect as hotel_app. The role owns nothing and cannot run DDL;
-- migrations and batch loading run as the database owner. hotel-booking-migrate sets the password.
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'hotel_app') THEN
        CREATE ROLE hotel_app NOLOGIN;
    END IF;
END;
$$;

-- The server cancels runaway queries before the client timeout, and the API answers 503.
ALTER ROLE hotel_app SET statement_timeout = '10s';

GRANT USAGE ON SCHEMA public TO hotel_app;

GRANT SELECT ON
    hotels, staff_members, room_types, rooms, room_rates, guests, bookings, booking_rooms,
    payments, refunds, booking_status_history, room_stays, housekeeping_tasks,
    booking_summary, room_rate_periods, hotel_daily_stats
TO hotel_app;

-- UPDATE also covers SELECT ... FOR UPDATE / FOR SHARE row locks.
GRANT INSERT, UPDATE ON
    hotels, staff_members, room_types, rooms, guests, bookings, booking_rooms,
    payments, refunds, room_stays, housekeeping_tasks
TO hotel_app;
GRANT INSERT ON room_rates TO hotel_app;

-- Only catalog rows created by mistake can be deleted; foreign keys reject rows that are in use.
GRANT DELETE ON room_types, rooms, guests TO hotel_app;

GRANT EXECUTE ON FUNCTION refresh_hotel_daily_stats() TO hotel_app;
