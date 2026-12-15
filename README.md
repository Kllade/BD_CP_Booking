# Бронирование гостиниц

Курсовой проект по базам данных. Приложение позволяет искать и бронировать номера, оформлять заезд и выезд, вести уборку, платежи и возвраты. PostgreSQL хранит 13 связанных предметных таблиц и рассчитывает отчёты по загрузке, бронированиям и оплате.

Стек проекта — Python, FastAPI, asyncpg, PostgreSQL 16 и PgQueuer. Интерфейс для проверки API — Swagger UI.

## Запуск

Понадобится Docker с Compose. Команды для Bash или Zsh выполняются из корня проекта.

```bash
if [ ! -e .env ]; then
    (umask 077; printf 'POSTGRES_PASSWORD=%s\nAPP_DB_PASSWORD=%s\n' "$(openssl rand -hex 32)" "$(openssl rand -hex 32)" > .env)
fi
docker compose up -d --build --wait
```

Сервис `migrate` применяет миграции от имени владельца БД и задаёт пароль роли `hotel_app`. API и воркер подключаются как `hotel_app`: у этой роли нет прав на DDL, журнал аудита и удаление финансовых записей. Если раньше вы запускали проект со старой схемой, удалите том командой `docker compose down -v`.

Для первого запуска загрузите примеры в пустую БД.

```bash
docker compose exec -T db psql -U hotel_booking -d hotel_booking -v ON_ERROR_STOP=1 < sql/demo_data.sql
```

Откройте [Swagger UI](http://127.0.0.1:8000/docs). Для быстрого знакомства выполните `GET /api/v1/hotels`, затем отправьте пример из `POST /api/v1/bookings` и откройте `GET /api/v1/guests/1/bookings`. У гостя появится бронь в статусе `pending`, номера будут удержаны на выбранные даты.

`docker compose down` остановит сервисы и сохранит данные.

### Локальный запуск

С установленными PostgreSQL 16 и `uv` можно запустить API локально. Создайте пустую БД от роли с правом `CREATEDB`.

```bash
uv sync --locked
createdb hotel_booking_demo
DATABASE_URL='postgresql:///hotel_booking_demo' APP_DB_PASSWORD=app-password uv run --locked hotel-booking-migrate
psql -X -v ON_ERROR_STOP=1 -d hotel_booking_demo -f sql/demo_data.sql
DATABASE_URL='postgresql:///hotel_booking_demo' uv run --locked hotel-booking-init-queue
export DATABASE_URL='postgresql://hotel_app:app-password@localhost/hotel_booking_demo'
uv run --locked uvicorn hotel_booking.web.app:app --host 127.0.0.1
```

Миграции создают роль `hotel_app`, поэтому владельцу БД нужно право `CREATEROLE`. В другом терминале запустите воркер командой `DATABASE_URL='postgresql://hotel_app:app-password@localhost/hotel_booking_demo' uv run --locked hotel-booking-worker`.

## Данные

`sql/demo_data.sql` — небольшой набор с бронями в июле 2030 года. На нём построены примеры выше и функциональные тесты.

`sql/seed.sql` генерирует воспроизводимый набор относительно текущей даты: брони за два года назад и на три месяца вперёд, история статусов, проживания, уборки, платежи и возвраты. Масштаб — число гостиниц по 25 номеров. По умолчанию одна гостиница — около 25 000 строк в 13 таблицах. При `seed.scale=40` получается около 120 000 броней — на этом наборе снято [исследование производительности](docs/performance.md). Скрипт загружается в пустую БД вместо демоданных.

```bash
docker compose exec -T -e PGOPTIONS='-c seed.scale=40' db psql -U hotel_booking -d hotel_booking -v ON_ERROR_STOP=1 < sql/seed.sql
```

Прайс-лист тарифов загружается пакетом. CSV копируется как текст в промежуточную таблицу, затем `import_room_rates()` проверяет и переносит каждую строку отдельно. Отклонённые строки остаются в `room_rate_import` с причиной. Даты — в формате `ГГГГ-ММ-ДД`, тариф нельзя начать в прошлом.

```sql
\copy room_rate_import (hotel_id, room_number, valid_from, nightly_rate) FROM 'rates.csv' WITH (FORMAT csv, HEADER true)
SELECT * FROM import_room_rates();
SELECT line_no, hotel_id, room_number, error FROM room_rate_import WHERE error IS NOT NULL;
```

## Тесты

Тестам нужен PostgreSQL 16 и роль с правами `CREATEDB` и `CREATEROLE`. Каждый тест создаёт отдельную БД, применяет миграции и демоданные, запускает API и воркер под ролью `hotel_app`.

```bash
TEST_DATABASE_URL='postgresql:///postgres' uv run --locked pytest
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy
```

## Документация

- [Модель данных](docs/model.md): ER-диаграмма, функциональные зависимости, политика удаления, что проверяет база и что приложение, производные данные и история.
- [Конкурентный доступ](docs/concurrency.md): двойное бронирование без защиты и с защитой на двух сессиях `psql`.
- [Производительность](docs/performance.md): планы запросов до и после индексов, цена записи.

[Схема связей](sql/schema.erd.json) · [Миграции](src/hotel_booking/migrations) · [Функциональные тесты](tests_functional)
