-- 002. Сохранение истории при изменении каталога
-- Для каждого нового поля сначала добавляем столбец, заполняем его и только потом требуем NOT NULL.

-- 1. Восстанавливаем дату ввода по первому тарифу или заезду.
-- Если сведений нет, берём сегодня, но в любом случае раньше даты вывода.
ALTER TABLE rooms ADD COLUMN commissioned_on DATE;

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

-- 2. Для старых продаж единственный доступный источник типа номера — текущий каталог.
ALTER TABLE booking_rooms ADD COLUMN room_type_id BIGINT;

UPDATE booking_rooms AS position
SET room_type_id = room.room_type_id
FROM rooms AS room
WHERE room.id = position.room_id;

ALTER TABLE booking_rooms
    ALTER COLUMN room_type_id SET NOT NULL,
    ADD FOREIGN KEY (room_type_id) REFERENCES room_types (id) ON DELETE RESTRICT;

-- При новых продажах запоминаем тип в момент оформления.
CREATE FUNCTION snapshot_room_type() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    SELECT room_type_id INTO NEW.room_type_id FROM rooms WHERE id = NEW.room_id;
    RETURN NEW;
END;
$$;

CREATE TRIGGER booking_rooms_room_type BEFORE INSERT ON booking_rooms
FOR EACH ROW EXECUTE FUNCTION snapshot_room_type();

-- 3. Перед проверкой регистра приводим старые адреса к единому виду.
UPDATE guests SET email = lower(email) WHERE email <> lower(email);
ALTER TABLE guests ADD CHECK (email = lower(email));
