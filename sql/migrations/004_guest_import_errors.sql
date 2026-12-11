-- 004: журнал ошибок пакетной загрузки.
--
-- Строки, отклонённые при импорте CSV, сохраняются с причиной отказа, чтобы
-- загрузку можно было разобрать и повторить. Журнал не входит в предметные
-- таблицы и не участвует в отчётах.

BEGIN;

CREATE TABLE IF NOT EXISTS guest_import_errors (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    batch_id UUID NOT NULL,
    line_number BIGINT NOT NULL CHECK (line_number > 0),
    email TEXT,
    reason TEXT NOT NULL,
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT statement_timestamp()
);

CREATE INDEX IF NOT EXISTS guest_import_errors_batch_idx ON guest_import_errors (batch_id, line_number);

COMMIT;
