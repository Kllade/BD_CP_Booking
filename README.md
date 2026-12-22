# Бронирование гостиниц

REST API для поиска номеров, бронирования, оплаты, заселения и уборки. Стек — PostgreSQL 16, FastAPI, asyncpg и PgQueuer.

## Первый запуск

Нужны Docker Compose и Bash или Zsh. Из корня проекта запустите PostgreSQL. Для уже настроенной базы переходите сразу к разделу «Запуск и демонстрация».

```bash
if [ ! -e .env ]; then
    (umask 077; printf 'POSTGRES_PASSWORD=%s\nAPP_DB_PASSWORD=%s\n' "$(openssl rand -hex 32)" "$(openssl rand -hex 32)" > .env)
fi
docker compose up -d --wait db
```

В пустой базе вручную создайте схему, примените миграции и задайте пароль роли приложения. Выполняйте команды по порядку, при ошибке остановитесь.

```bash
docker compose exec -T db psql -X -U hotel_booking -d hotel_booking -v ON_ERROR_STOP=1 -1 -f - < sql/migrations/001_schema.sql
docker compose exec -T db psql -X -U hotel_booking -d hotel_booking -v ON_ERROR_STOP=1 -1 -f - < sql/migrations/002_room_history.sql
docker compose exec -T db psql -X -U hotel_booking -d hotel_booking -v ON_ERROR_STOP=1 -1 -f - < sql/migrations/003_monthly_revenue.sql
docker compose exec -T db psql -X -U hotel_booking -d hotel_booking -v ON_ERROR_STOP=1 -1 -f - < sql/migrations/004_guest_import.sql
docker compose exec -T db psql -X -U hotel_booking -d hotel_booking -v ON_ERROR_STOP=1 <<'SQL'
\getenv app_password APP_DB_PASSWORD
ALTER ROLE hotel_app LOGIN PASSWORD :'app_password';
SQL
```

Загрузите один набор данных. Команда ниже создаёт 3 125 броней. Для примера в Swagger замените `generate_data.sql` на `demo_data.sql`.

```bash
docker compose exec -T db psql -X -U hotel_booking -d hotel_booking -v ON_ERROR_STOP=1 < sql/generate_data.sql
```

## Запуск и демонстрация

```bash
docker compose up -d --build --wait
```

Откройте [Swagger UI](http://127.0.0.1:8000/docs). На свежих данных из `demo_data.sql` выполните `POST /api/v1/bookings` с готовым примером для номера 102. Две ночи стоят 8 400 ₽. Повторный запрос вернёт `409 rooms_unavailable`.

Гостей можно загрузить из CSV. В примере на демоданных 2 строки принимаются, 5 отклоняются. Причины записываются в `guest_import_errors`.

```bash
docker compose run --rm -v "$PWD/sql/guests_example.csv:/tmp/guests.csv:ro" api hotel-booking-import-guests /tmp/guests.csv
docker compose exec -T db psql -X -U hotel_booking -d hotel_booking -c 'SELECT line_number, email, reason FROM guest_import_errors ORDER BY id'
```

Остановка с сохранением данных — `docker compose down`. Для тестов нужен отдельный сервер PostgreSQL 16 с правами `CREATEDB` и `CREATEROLE`. Тесты меняют пароль роли `hotel_app` на всём сервере.

```bash
TEST_DATABASE_URL='postgresql:///postgres' uv run --locked pytest
```
