-- 004. Журнал пакетной загрузки гостей
-- Отклонённые строки CSV сохраняются с причиной, чтобы файл можно было исправить и загрузить повторно.
CREATE TABLE guest_import_errors (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    batch_id UUID NOT NULL,
    line_number BIGINT NOT NULL CHECK (line_number > 0),
    email TEXT,
    reason TEXT NOT NULL,
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT statement_timestamp()
);

CREATE INDEX guest_import_errors_batch_idx ON guest_import_errors (batch_id, line_number);

-- Приложение только добавляет записи. Разбирает журнал владелец базы.
GRANT INSERT ON guest_import_errors TO hotel_app;
