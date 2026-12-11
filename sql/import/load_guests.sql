-- Проверка и загрузка гостей из промежуточной таблицы.
--
-- Ожидает временную таблицу guest_import_staging (full_name, email, phone),
-- заполненную через COPY. Строки, не прошедшие проверку, не попадают в guests
-- и фиксируются в guest_import_errors с причиной отказа.
--
-- Пустая строка в phone означает «телефон не указан» и приводится к NULL.
-- Из повторяющихся почт принимается первая строка файла, остальные отклоняются.
-- Из приложения файл выполняет hotel-booking-import-guests: он создаёт
-- промежуточную таблицу, копирует CSV и запускает этот скрипт.
-- Вручную через psql:
--   CREATE TEMP TABLE guest_import_staging (full_name TEXT, email TEXT, phone TEXT);
--   \copy guest_import_staging FROM 'guests.csv' WITH (FORMAT csv, HEADER true)
--   \i sql/import/load_guests.sql

WITH staged AS (
    SELECT row_number() OVER () AS line_number,
           btrim(full_name) AS full_name,
           lower(btrim(email)) AS email,
           nullif(btrim(phone), '') AS phone
    FROM guest_import_staging
),
numbered AS (
    SELECT staged.*,
           row_number() OVER (PARTITION BY staged.email ORDER BY staged.line_number) AS occurrence
    FROM staged
),
rejected AS (
    INSERT INTO guest_import_errors (batch_id, line_number, email, reason)
    SELECT current_setting('app.import_batch_id')::uuid,
           numbered.line_number,
           numbered.email,
           CASE
               WHEN coalesce(numbered.full_name, '') = '' THEN 'empty_full_name'
               WHEN coalesce(numbered.email, '') = '' THEN 'empty_email'
               WHEN numbered.phone IS NOT NULL AND numbered.phone !~ '^\+[1-9][0-9]{9,14}$' THEN 'invalid_phone'
               WHEN numbered.occurrence > 1 THEN 'duplicate_in_file'
               ELSE 'duplicate_email'
           END
    FROM numbered
    LEFT JOIN guests AS guest ON guest.email = numbered.email
    WHERE coalesce(numbered.full_name, '') = ''
       OR coalesce(numbered.email, '') = ''
       OR (numbered.phone IS NOT NULL AND numbered.phone !~ '^\+[1-9][0-9]{9,14}$')
       OR numbered.occurrence > 1
       OR guest.id IS NOT NULL
    RETURNING line_number
),
accepted AS (
    INSERT INTO guests (full_name, email, phone)
    SELECT numbered.full_name,
           numbered.email,
           numbered.phone
    FROM numbered
    LEFT JOIN guests AS guest ON guest.email = numbered.email
    WHERE coalesce(numbered.full_name, '') <> ''
      AND coalesce(numbered.email, '') <> ''
      AND (numbered.phone IS NULL OR numbered.phone ~ '^\+[1-9][0-9]{9,14}$')
      AND numbered.occurrence = 1
      AND guest.id IS NULL
    RETURNING id
)
SELECT (SELECT count(*) FROM staged) AS staged_rows,
       (SELECT count(*) FROM accepted) AS imported_rows,
       (SELECT count(*) FROM rejected) AS rejected_rows;
