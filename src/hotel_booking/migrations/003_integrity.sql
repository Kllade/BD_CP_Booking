-- Explicit delete policy. Bookings, money movements and journals are never deleted physically:
-- cancellations are soft (cancelled_at, statuses, dismissed_at), so every reference restricts deletion.
-- Rate versions belong to their room and go away with a room that was created by mistake.
-- ON UPDATE is not needed: all keys are GENERATED ALWAYS AS IDENTITY and never change.

ALTER TABLE staff_members
    DROP CONSTRAINT staff_members_hotel_id_fkey,
    ADD CONSTRAINT staff_members_hotel_id_fkey FOREIGN KEY (hotel_id) REFERENCES hotels (id) ON DELETE RESTRICT;

ALTER TABLE rooms
    DROP CONSTRAINT rooms_hotel_id_fkey,
    DROP CONSTRAINT rooms_room_type_id_fkey,
    ADD CONSTRAINT rooms_hotel_id_fkey FOREIGN KEY (hotel_id) REFERENCES hotels (id) ON DELETE RESTRICT,
    ADD CONSTRAINT rooms_room_type_id_fkey FOREIGN KEY (room_type_id) REFERENCES room_types (id) ON DELETE RESTRICT;

ALTER TABLE room_rates
    DROP CONSTRAINT room_rates_room_id_fkey,
    ADD CONSTRAINT room_rates_room_id_fkey FOREIGN KEY (room_id) REFERENCES rooms (id) ON DELETE CASCADE;

ALTER TABLE bookings
    DROP CONSTRAINT bookings_hotel_id_fkey,
    DROP CONSTRAINT bookings_guest_id_fkey,
    ADD CONSTRAINT bookings_hotel_id_fkey FOREIGN KEY (hotel_id) REFERENCES hotels (id) ON DELETE RESTRICT,
    ADD CONSTRAINT bookings_guest_id_fkey FOREIGN KEY (guest_id) REFERENCES guests (id) ON DELETE RESTRICT;

ALTER TABLE booking_rooms
    DROP CONSTRAINT booking_rooms_hotel_id_booking_id_fkey,
    DROP CONSTRAINT booking_rooms_hotel_id_room_id_fkey,
    ADD CONSTRAINT booking_rooms_hotel_id_booking_id_fkey
        FOREIGN KEY (hotel_id, booking_id) REFERENCES bookings (hotel_id, id) ON DELETE RESTRICT,
    ADD CONSTRAINT booking_rooms_hotel_id_room_id_fkey
        FOREIGN KEY (hotel_id, room_id) REFERENCES rooms (hotel_id, id) ON DELETE RESTRICT;

ALTER TABLE payments
    DROP CONSTRAINT payments_booking_id_fkey,
    DROP CONSTRAINT payments_accepted_by_fkey,
    ADD CONSTRAINT payments_booking_id_fkey FOREIGN KEY (booking_id) REFERENCES bookings (id) ON DELETE RESTRICT,
    ADD CONSTRAINT payments_accepted_by_fkey
        FOREIGN KEY (accepted_by) REFERENCES staff_members (id) ON DELETE RESTRICT;

ALTER TABLE refunds
    DROP CONSTRAINT refunds_booking_id_payment_id_fkey,
    DROP CONSTRAINT refunds_booking_id_room_id_fkey,
    DROP CONSTRAINT refunds_processed_by_fkey,
    ADD CONSTRAINT refunds_booking_id_payment_id_fkey
        FOREIGN KEY (booking_id, payment_id) REFERENCES payments (booking_id, id) ON DELETE RESTRICT,
    ADD CONSTRAINT refunds_booking_id_room_id_fkey
        FOREIGN KEY (booking_id, room_id) REFERENCES booking_rooms (booking_id, room_id) ON DELETE RESTRICT,
    ADD CONSTRAINT refunds_processed_by_fkey
        FOREIGN KEY (processed_by) REFERENCES staff_members (id) ON DELETE RESTRICT;

ALTER TABLE booking_status_history
    DROP CONSTRAINT booking_status_history_booking_id_fkey,
    DROP CONSTRAINT booking_status_history_changed_by_fkey,
    ADD CONSTRAINT booking_status_history_booking_id_fkey
        FOREIGN KEY (booking_id) REFERENCES bookings (id) ON DELETE RESTRICT,
    ADD CONSTRAINT booking_status_history_changed_by_fkey
        FOREIGN KEY (changed_by) REFERENCES staff_members (id) ON DELETE RESTRICT;

ALTER TABLE room_stays
    DROP CONSTRAINT room_stays_booking_id_room_id_fkey,
    DROP CONSTRAINT room_stays_checked_in_by_fkey,
    DROP CONSTRAINT room_stays_checked_out_by_fkey,
    ADD CONSTRAINT room_stays_booking_id_room_id_fkey
        FOREIGN KEY (booking_id, room_id) REFERENCES booking_rooms (booking_id, room_id) ON DELETE RESTRICT,
    ADD CONSTRAINT room_stays_checked_in_by_fkey
        FOREIGN KEY (checked_in_by) REFERENCES staff_members (id) ON DELETE RESTRICT,
    ADD CONSTRAINT room_stays_checked_out_by_fkey
        FOREIGN KEY (checked_out_by) REFERENCES staff_members (id) ON DELETE RESTRICT;

ALTER TABLE housekeeping_tasks
    DROP CONSTRAINT housekeeping_tasks_room_stay_id_fkey,
    DROP CONSTRAINT housekeeping_tasks_assigned_to_fkey,
    ADD CONSTRAINT housekeeping_tasks_room_stay_id_fkey
        FOREIGN KEY (room_stay_id) REFERENCES room_stays (id) ON DELETE RESTRICT,
    ADD CONSTRAINT housekeeping_tasks_assigned_to_fkey
        FOREIGN KEY (assigned_to) REFERENCES staff_members (id) ON DELETE RESTRICT;

-- A completed refund names the employee and the provider reference; the reference cannot precede completion.
ALTER TABLE refunds
    ADD CHECK ((status = 'completed') = (processed_by IS NOT NULL)),
    ADD CHECK (status = 'completed' OR provider_ref IS NULL),
    ADD CHECK (completed_at >= created_at);

-- Emails are stored in lower case, so UNIQUE (email) no longer depends on letter case.
UPDATE guests SET email = lower(email) WHERE email <> lower(email);
ALTER TABLE guests ADD CHECK (email = lower(email));
