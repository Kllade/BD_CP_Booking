-- 001: дата ввода номера в номерной фонд.
--
-- До миграции отчёт о загрузке считал любой номер существующим на все даты,
-- поэтому добавление номера задним числом переписывало прошлые дни (дефект Д3).
-- Теперь фонд на дату определяется интервалом [commissioned_on, decommissioned_on).
--
-- Для уже существующих номеров дата восстанавливается по самому раннему
-- известному факту: первой брони или первому тарифу. Если фактов нет, берётся
-- дата вывода из фонда, иначе текущая дата. Данные не теряются.
--
-- Миграция идемпотентна: на схеме, где колонка уже есть, она ничего не меняет.

BEGIN;

DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = current_schema() AND table_name = 'rooms' AND column_name = 'commissioned_on'
    ) THEN
        RETURN;
    END IF;

    ALTER TABLE rooms ADD COLUMN commissioned_on DATE NOT NULL DEFAULT current_date;

    UPDATE rooms AS room
    SET commissioned_on = LEAST(
        COALESCE(facts.first_seen, room.decommissioned_on, current_date),
        COALESCE(room.decommissioned_on, 'infinity'::date)
    )
    FROM (
        SELECT room_id, min(first_seen) AS first_seen
        FROM (
            SELECT room_id, min(check_in) AS first_seen FROM booking_rooms GROUP BY room_id
            UNION ALL
            SELECT room_id, min(valid_from) AS first_seen FROM room_rates GROUP BY room_id
        ) AS known
        GROUP BY room_id
    ) AS facts
    WHERE facts.room_id = room.id;

    ALTER TABLE rooms ADD CONSTRAINT rooms_commissioned_before_decommissioned CHECK (
        decommissioned_on IS NULL OR commissioned_on <= decommissioned_on
    );

    CREATE INDEX rooms_hotel_commissioned_idx ON rooms (hotel_id, commissioned_on);
END;
$$;

COMMIT;
