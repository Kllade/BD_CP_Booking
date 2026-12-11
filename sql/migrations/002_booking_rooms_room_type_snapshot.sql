-- 002: снимок типа номера в позиции брони.
--
-- Отчёт «стоимость по типам» брал текущий rooms.room_type_id, поэтому смена типа
-- номера переписывала прошлые отчёты (дефект Д2). Тип на момент бронирования —
-- самостоятельный факт сделки, как agreed_nightly_rate, и должен фиксироваться
-- в позиции брони.
--
-- Заполнение выполняется из текущего типа номера: для уже существующих броней
-- это лучшее доступное приближение. Миграция идемпотентна.

BEGIN;

DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = current_schema() AND table_name = 'booking_rooms' AND column_name = 'room_type_id'
    ) THEN
        RETURN;
    END IF;

    ALTER TABLE booking_rooms ADD COLUMN room_type_id BIGINT;

    UPDATE booking_rooms AS position
    SET room_type_id = room.room_type_id
    FROM rooms AS room
    WHERE room.id = position.room_id;

    ALTER TABLE booking_rooms ALTER COLUMN room_type_id SET NOT NULL;

    ALTER TABLE booking_rooms
        ADD CONSTRAINT booking_rooms_room_type_fk FOREIGN KEY (room_type_id) REFERENCES room_types (id)
        ON DELETE RESTRICT;

    CREATE INDEX booking_rooms_hotel_type_idx ON booking_rooms (hotel_id, room_type_id)
        WHERE cancelled_at IS NULL;
END;
$$;

COMMIT;
