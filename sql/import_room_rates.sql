-- В psql от имени владельца сначала загрузите CSV, затем выполните этот файл.
-- \copy room_rate_import (hotel_id, room_number, valid_from, nightly_rate) FROM 'rates.csv' CSV HEADER
-- При ошибке откатывается вставка одного тарифа, причина остаётся в исходной строке.
DO $$
DECLARE
    line room_rate_import%ROWTYPE;
    target_room BIGINT;
    reason TEXT;
BEGIN
    FOR line IN
        SELECT * FROM room_rate_import WHERE imported_at IS NULL AND error IS NULL ORDER BY line_no FOR UPDATE
    LOOP
        reason := NULL;
        BEGIN
            -- Фиксируем формат ГГГГ-ММ-ДД независимо от DateStyle сеанса.
            IF line.valid_from !~ '^\d{4}-\d{2}-\d{2}$' THEN
                RAISE EXCEPTION USING
                    ERRCODE = 'invalid_datetime_format',
                    MESSAGE = 'дата должна быть в формате ГГГГ-ММ-ДД';
            END IF;
            SELECT id INTO STRICT target_room
            FROM rooms
            WHERE hotel_id = line.hotel_id::bigint AND number = btrim(line.room_number);
            INSERT INTO room_rates (room_id, valid_from, nightly_rate)
            VALUES (target_room, line.valid_from::date, line.nightly_rate::numeric(10, 2));
        EXCEPTION
            WHEN no_data_found THEN
                reason := 'Номер не найден';
            WHEN invalid_text_representation OR invalid_datetime_format OR datetime_field_overflow
                OR numeric_value_out_of_range THEN
                reason := 'Неверный формат значения: ' || SQLERRM;
            WHEN not_null_violation THEN
                reason := 'Не заполнено обязательное поле';
            WHEN unique_violation THEN
                reason := 'Версия тарифа с этой датой уже есть';
            WHEN check_violation THEN
                reason := 'Нарушено ограничение: ' || SQLERRM;
        END;
        IF reason IS NULL THEN
            UPDATE room_rate_import SET imported_at = statement_timestamp() WHERE line_no = line.line_no;
        ELSE
            UPDATE room_rate_import SET error = reason WHERE line_no = line.line_no;
        END IF;
    END LOOP;
END;
$$;

SELECT line_no, error FROM room_rate_import WHERE error IS NOT NULL ORDER BY line_no;
