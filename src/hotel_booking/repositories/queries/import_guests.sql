-- Проверка и загрузка гостей из временной таблицы guest_import_staging. $1 — идентификатор пакета.
WITH staged AS (
    SELECT line_number, full_name, lower(email) AS email, nullif(phone, '') AS phone
    FROM guest_import_staging
),
validated AS (
    SELECT staged.*,
           CASE
               WHEN coalesce(full_name, '') = '' THEN 'empty_full_name'
               WHEN length(full_name) > 200 THEN 'full_name_too_long'
               WHEN coalesce(email, '') = '' THEN 'empty_email'
               WHEN length(email) > 254 OR email !~ '^[^\s@]+@[^\s@]+\.[^\s@]+$' THEN 'invalid_email'
               WHEN phone !~ '^\+[1-9][0-9]{9,14}$' THEN 'invalid_phone'
               WHEN EXISTS (SELECT 1 FROM guests AS guest WHERE guest.email = staged.email) THEN 'duplicate_email'
           END AS error
    FROM staged
),
-- Повтор ищем только среди верных строк: ошибочная строка не должна мешать исправленной.
numbered AS (
    SELECT validated.*,
           row_number() OVER (PARTITION BY email, error IS NULL ORDER BY line_number) AS occurrence
    FROM validated
),
checked AS (
    SELECT line_number, full_name, email, phone,
           CASE WHEN error IS NULL AND occurrence > 1 THEN 'duplicate_in_file' ELSE error END AS reason
    FROM numbered
),
rejected AS (
    INSERT INTO guest_import_errors (batch_id, line_number, email, reason)
    SELECT $1::uuid, line_number, email, reason
    FROM checked
    WHERE reason IS NOT NULL
    ORDER BY line_number
    RETURNING 1
),
accepted AS (
    INSERT INTO guests (full_name, email, phone)
    SELECT full_name, email, phone
    FROM checked
    WHERE reason IS NULL
    ORDER BY line_number
    RETURNING 1
)
SELECT (SELECT count(*) FROM checked) AS staged_rows,
       (SELECT count(*) FROM accepted) AS imported_rows,
       (SELECT count(*) FROM rejected) AS rejected_rows;
