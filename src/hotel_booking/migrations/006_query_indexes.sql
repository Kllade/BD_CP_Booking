-- Indexes chosen by the performance study in docs/performance.md (EXPLAIN ANALYZE on about 120 000 bookings).

-- Guest's bookings: GET /guests/{id}/bookings; also the foreign key check when a guest is deleted.
CREATE INDEX bookings_guest_idx ON bookings (guest_id, id);

-- Booking value report: uncancelled positions of a hotel that end after the period start.
CREATE INDEX booking_rooms_hotel_check_out_idx ON booking_rooms (hotel_id, check_out) WHERE cancelled_at IS NULL;

-- Staff activity report: actions of one employee within the period.
CREATE INDEX booking_status_history_staff_idx ON booking_status_history (changed_by, changed_at);
CREATE INDEX room_stays_checked_in_by_idx ON room_stays (checked_in_by, checked_in_at);
CREATE INDEX room_stays_checked_out_by_idx ON room_stays (checked_out_by, checked_out_at);
CREATE INDEX housekeeping_tasks_assigned_idx ON housekeeping_tasks (assigned_to, completed_at);
CREATE INDEX payments_cash_by_staff_idx ON payments (accepted_by, completed_at)
    WHERE method = 'cash' AND status = 'succeeded';
CREATE INDEX refunds_completed_by_staff_idx ON refunds (processed_by, completed_at) WHERE status = 'completed';
