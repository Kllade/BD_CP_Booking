# Бронирование гостиниц

REST API для гостиниц: поиск номеров, бронирование, оплата, заселение, уборка и отчёты. Стек: PostgreSQL 16, FastAPI, asyncpg, PgQueuer, Docker Compose.

## Предметная область

Гость выбирает один или несколько номеров на нужные даты и создаёт заявку. Номера сразу закрепляются за ним. Администратор или управляющий подтверждает заявку или отклоняет её. Подтверждённую бронь оплачивают картой или наличными, можно частями. При заезде сотрудник отмечает заселение, при выезде создаётся задача на уборку и отправляется уведомление о ней. Если после отмены гость переплатил, система оформляет возврат.

```mermaid
erDiagram
    hotels ||--o{ rooms : "номера"
    hotels ||--o{ staff_members : "сотрудники"
    hotels ||--o{ bookings : "брони"
    room_types ||--o{ rooms : "тип"
    rooms ||--o{ room_rates : "тарифы"
    guests ||--o{ bookings : "гость"
    bookings ||--|{ booking_rooms : "номера в брони"
    rooms ||--o{ booking_rooms : "номер"
    room_types ||--o{ booking_rooms : "проданный тип"
    bookings ||--o{ booking_status_history : "история"
    booking_rooms ||--o| room_stays : "проживание"
    room_stays ||--o| housekeeping_tasks : "уборка"
    bookings ||--o{ payments : "платежи"
    payments ||--o{ refunds : "возвраты"
    booking_rooms |o--o{ refunds : "отменённый номер"
```

Сотрудник, выполнивший действие, указывается в истории статусов, проживаниях, уборках, наличных платежах и возвратах.

## Запуск

Нужны Docker Compose и Bash или Zsh. Команды выполняются по порядку из корня проекта.

1. Создать файл с паролями:

```bash
[ -e .env ] || (umask 077; printf 'POSTGRES_PASSWORD=%s\nAPP_DB_PASSWORD=%s\n' "$(openssl rand -hex 32)" "$(openssl rand -hex 32)" > .env)
```

2. Запустить базу и применить миграции:

```bash
docker compose up -d --wait db
for file in sql/migrations/*.sql; do
    docker compose exec -T db psql -X -U hotel_booking -d hotel_booking -v ON_ERROR_STOP=1 -1 -f - < "$file" || break
done
```

3. Задать пароль роли приложения:

```bash
docker compose exec -T db psql -X -U hotel_booking -d hotel_booking -v ON_ERROR_STOP=1 <<'SQL'
\getenv app_password APP_DB_PASSWORD
ALTER ROLE hotel_app LOGIN PASSWORD :'app_password';
SQL
```

4. Загрузить данные: одна гостиница, 3 125 броней, даты считаются от сегодняшнего дня:

```bash
docker compose exec -T db psql -X -U hotel_booking -d hotel_booking -v ON_ERROR_STOP=1 < sql/generate_data.sql
```

5. Запустить API и обработчик очереди:

```bash
docker compose up -d --build --wait
```

Шаги 1–4 нужны один раз. Дальше достаточно `docker compose up -d --wait`.

Swagger UI: http://127.0.0.1:8000/docs

| Действие | Команда |
|---|---|
| Остановить, данные сохранятся | `docker compose down` |
| Удалить базу, затем повторить шаги 2–5 | `docker compose down -v` |

Если база уже создана по миграциям 001 и 002, примените только новую:

```bash
docker compose exec -T db psql -X -U hotel_booking -d hotel_booking -v ON_ERROR_STOP=1 -1 -f - < sql/migrations/003_stay_rules.sql
```

## Сценарий показа

Выполняется в Swagger на свежих данных, загруженных в тот же день. Адреса указаны без префикса `/api/v1`. Сотрудник 1 — администратор, 3 — горничная. Номера 105 и 107 имеют `id` 5 и 7. Даты в готовом примере подставляются при запуске API: если он запущен вчера, выполните `docker compose restart api`.

| № | Запрос | Тело | Результат |
|---|---|---|---|
| 1 | `GET /rooms/available` | город Казань, с сегодня на 2 ночи, 2 гостя | Список свободных номеров с ценой |
| 2 | `POST /bookings` | готовый пример: номера 5 и 7, 3 гостя, 2 ночи | Бронь `pending`, 15 400 ₽ |
| 3 | `POST /bookings` ещё раз | то же самое | `409 rooms_unavailable`: номер нельзя продать дважды |
| 4 | `PATCH /bookings/{id}/decision` | `{"decision": "confirmed", "staff_id": 1}` | Статус `confirmed` |
| 5 | `POST /bookings/{id}/payments` | `{"amount": 15400, "method": "cash", "staff_id": 1}` | Платёж принят. Ещё 1 ₽ — `409 overpayment` |
| 6 | `POST /bookings/{id}/rooms/7/cancel` | `{"staff_id": 1}` | Стоимость 7 700 ₽, создан возврат на 7 700 ₽ |
| 7 | `GET /hotels/1/refunds`, затем `POST /refunds/{id}/complete` | `{"staff_id": 1}` | Возврат `completed` |
| 8 | `POST /bookings/{id}/rooms/5/check-in`, затем `check-out` | `{"staff_id": 1}` | Гость заселён и выехал, создана задача на уборку |
| 9 | `PATCH /housekeeping-tasks/{id}` | `{"status": "in_progress", "staff_id": 3}`, затем `"done"` | Номер снова готов |
| 10 | `GET /hotels/1/reports/performance` | последние 7 дней | Продажи, загрузка и доход на номер по дням |

История изменений этой брони в журнале аудита:

```bash
docker compose exec -T db psql -X -U hotel_booking -d hotel_booking -c "SELECT operation, table_name, staff_id, old_row->>'status' AS old_status, new_row->>'status' AS new_status FROM audit_log ORDER BY id"
```

## Загрузка тарифов из CSV

Тарифы загружаются скриптом `sql/import_room_rates.sql`. Команды и формат файла описаны в его начале. Для отклонённых строк сохраняется причина.

## Тесты

Нужен [uv](https://docs.astral.sh/uv/). Тесты работают в отдельном PostgreSQL и не трогают основную базу. Полный прогон занимает около 4 минут.

```bash
docker run -d --rm --name hotel-tests -e POSTGRES_PASSWORD=test -p 127.0.0.1:55432:5432 postgres:16
export TEST_DATABASE_URL='postgresql://postgres:test@127.0.0.1:55432/postgres'
uv run --locked pytest
docker stop hotel-tests
```

Только одновременное бронирование одного номера: `uv run --locked pytest -k competing`.

## Производительность

Набор из 125 000 броней загружается вместо обычного: удалите базу и повторите шаги 2 и 3. Скрипт выполняет три запроса и две вставки без восьми индексов и с ними, планы выводятся через `EXPLAIN (ANALYZE, BUFFERS)`.

```bash
docker compose exec -T -e PGOPTIONS='-c data.hotels=40' db psql -X -U hotel_booking -d hotel_booking -v ON_ERROR_STOP=1 < sql/generate_data.sql
docker compose exec -T db psql -X -U hotel_booking -d hotel_booking < sql/bench/indexes.sql
```
