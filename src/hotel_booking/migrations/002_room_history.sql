-- Reports must not change when the room catalog is edited later.
-- A room gets the first day it was in service, and every booked position keeps the room type that was sold.
-- Existing rows are backfilled from the data already stored.

ALTER TABLE rooms ADD COLUMN commissioned_on DATE;

-- The first rate or stay; a room without either counts from today. A room is in service before it is withdrawn.
UPDATE rooms AS room
SET commissioned_on = least(
    COALESCE(
        least(
            (SELECT min(valid_from) FROM room_rates WHERE room_id = room.id),
            (SELECT min(check_in) FROM booking_rooms WHERE room_id = room.id)
        ),
        current_date
    ),
    room.decommissioned_on - 1
);

ALTER TABLE rooms
    ALTER COLUMN commissioned_on SET DEFAULT current_date,
    ALTER COLUMN commissioned_on SET NOT NULL,
    ADD CHECK (decommissioned_on > commissioned_on);

ALTER TABLE booking_rooms ADD COLUMN room_type_id BIGINT;

UPDATE booking_rooms AS position
SET room_type_id = room.room_type_id
FROM rooms AS room
WHERE room.id = position.room_id;

ALTER TABLE booking_rooms
    ALTER COLUMN room_type_id SET NOT NULL,
    ADD FOREIGN KEY (room_type_id) REFERENCES room_types (id) ON DELETE RESTRICT;
