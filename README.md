# Бронирование гостиниц

Курсовой проект по базам данных. Приложение позволяет искать и бронировать номера, оформлять заезд и выезд, вести уборку, платежи и возвраты. PostgreSQL хранит 13 связанных предметных таблиц и рассчитывает отчёты по загрузке, бронированиям и оплате.

Стек проекта — Python, FastAPI, asyncpg, PostgreSQL 16 и PgQueuer. Интерфейс для проверки API — Swagger UI.

## Запуск

Понадобится Docker с Compose. Команды для Bash или Zsh выполняются из корня проекта.

```bash
if [ ! -e .env ]; then
    (umask 077; printf 'POSTGRES_PASSWORD=%s\n' "$(openssl rand -hex 32)" > .env)
fi
docker compose up -d --build --wait
```

Для первого запуска загрузите примеры в пустую БД.

```bash
docker compose exec -T db psql -U hotel_booking -d hotel_booking -v ON_ERROR_STOP=1 < sql/demo_data.sql
```

Откройте [Swagger UI](http://127.0.0.1:8000/docs). Для быстрого знакомства выполните `GET /api/v1/hotels`, затем отправьте пример из `POST /api/v1/bookings` и откройте `GET /api/v1/guests/1/bookings`. У гостя появится бронь в статусе `pending`, номера будут удержаны на выбранные даты.

`docker compose down` остановит сервисы и сохранит данные.

### Миграции

Схема применяется сервисом `migrate` до старта `api` и `worker`. Вручную:

```bash
docker compose run --rm migrate
```

Файлы `sql/migrations/NNN_*.sql` применяются по возрастанию номера, учёт ведётся в `schema_migrations`, повторный запуск ничего не меняет. Подробности — в [docs/analytics.md](docs/analytics.md).

### Набор данных

`sql/demo_data.sql` — 45 строк для демонстрации и тестов. Для объёмного набора есть воспроизводимый генератор:

```bash
docker compose exec -T db psql -U hotel_booking -d hotel_booking -v ON_ERROR_STOP=1 -v scale=1 -f - < sql/seed/generate_dataset.sql
```

`scale=1` даёт около 7 000 строк, `scale=10` — около 118 000. Генератор наполняет пустую БД и отсчитывает даты от текущей.

### Пакетная загрузка гостей

```bash
docker compose run --rm api hotel-booking-import-guests /path/to/guests.csv
```

CSV с колонками `full_name, email, phone`. Строки копируются через `COPY` во временную таблицу, проверяются и загружаются одной транзакцией; отклонённые попадают в `guest_import_errors` с причиной.

### Отчёты

`GET /api/v1/hotels/{hotel_id}/reports/*` — загрузка, стоимость по типам, переходы статусов, платежи, активность сотрудников, ADR/RevPAR по дням, рейтинг типов номеров и выручка по месяцам. Выручка по месяцам читается из материализованного представления: оно обновляется задачей воркера каждые 15 минут и вручную через `POST /reports/revenue-by-type/refresh`. Источник истины, способ обновления и допустимая задержка каждого показателя описаны в [docs/analytics.md](docs/analytics.md).

### Локальный запуск

С установленными PostgreSQL 16 и `uv` можно запустить API локально. Создайте пустую БД от роли с правом `CREATEDB`.

```bash
uv sync --locked
createdb hotel_booking_demo
psql -X -v ON_ERROR_STOP=1 -d hotel_booking_demo -f sql/schema.sql -f sql/demo_data.sql
export DATABASE_URL='postgresql:///hotel_booking_demo'
uv run --locked hotel-booking-init-queue
uv run --locked hotel-booking-migrate
uv run --locked uvicorn hotel_booking.web.app:app --host 127.0.0.1
```

В другом терминале запустите воркер командой `DATABASE_URL=postgresql:///hotel_booking_demo uv run --locked hotel-booking-worker`.

[Схема связей](sql/schema.erd.json) · [SQL-схема](sql/schema.sql) · [Аналитика и миграции](docs/analytics.md) · [Функциональные тесты](tests_functional)
