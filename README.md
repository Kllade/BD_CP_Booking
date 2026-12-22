# Бронирование гостиниц

Курсовая работа по базам данных. Гость выбирает номера на заданные даты. Администратор подтверждает бронь, принимает оплату, оформляет заезд и выезд. После выезда сотрудник получает задачу на уборку. Менеджер проверяет загрузку, продажи и движение денег.

**PostgreSQL 16 · Python 3.13 · FastAPI · asyncpg · PgQueuer**

[Модель и ER-диаграмма](docs/model.md) · [Проверка по ТЗ](docs/requirements.md) · [Конкурентный доступ](docs/concurrency.md) · [Измерения](docs/performance.md)

## 1. Запуск

В корне проекта выполните команды в Bash или Zsh. Нужен Docker с Compose. Пароли формируются один раз и хранятся локально в `.env`.

```bash
if [ ! -e .env ]; then
    (umask 077; printf 'POSTGRES_PASSWORD=%s\nAPP_DB_PASSWORD=%s\n' "$(openssl rand -hex 32)" "$(openssl rand -hex 32)" > .env)
fi
docker compose up -d --build --wait
```

Сервис `db` запускает PostgreSQL. От имени владельца `migrate` выполняет две миграции, затем `queue-init` устанавливает очередь. API и воркер подключаются под отдельной ролью `hotel_app`. [Проверка подключения](http://127.0.0.1:8000/health) · [Swagger UI](http://127.0.0.1:8000/docs).

## 2. Наполнение

Выберите **один** вариант для пустой базы. При повторном запуске уже заполненной базы этот шаг пропустите. Для обычной работы по ТЗ используйте первый вариант. Для показа с известными ценами и ID удобнее второй.

| Назначение | Файл | Объём |
|---|---|---|
| Основной учебный набор | [generate_data.sql](sql/generate_data.sql) | 1 гостиница, 25 номеров, 3 125 броней |
| Контрольный пример для Swagger и тестов | [demo_data.sql](sql/demo_data.sql) | 2 гостиницы, 4 номера, 4 брони в июле 2030 года |
| Исследование индексов в отдельной базе | [generate_data.sql](sql/generate_data.sql) с `data.hotels=40`, затем [bench/indexes.sql](sql/bench/indexes.sql) | 40 гостиниц, 125 000 броней. [Инструкция](docs/performance.md) |

**Основной набор.** Генератор создаёт по 125 броней на каждый номер. Начало каждого следующего пребывания сдвигается на шесть дней, продолжительность составляет от одной до трёх ночей. Даты привязаны к текущему дню. Для каждой заявки создаются соответствующие её статусу события, проживание, уборка, платежи и возврат. В конце скрипт выводит распределение броней по статусам.

```bash
docker compose exec -T db psql -X -U hotel_booking -d hotel_booking -v ON_ERROR_STOP=1 < sql/generate_data.sql
```

**Контрольный пример.** Выберите эту команду вместо предыдущей для сценария из раздела 3.

```bash
docker compose exec -T db psql -X -U hotel_booking -d hotel_booking -v ON_ERROR_STOP=1 < sql/demo_data.sql
```

Если основная база уже занята, для контрольного примера можно запустить отдельный экземпляр на порту 8001. У него будут свои контейнеры и том.

```bash
HTTP_LISTEN=127.0.0.1:8001 docker compose -p booking-demo up -d --build --wait
docker compose -p booking-demo exec -T db psql -X -U hotel_booking -d hotel_booking -v ON_ERROR_STOP=1 < sql/demo_data.sql
```

## 3. Демонстрация через Swagger

Откройте `/docs` на порту 8000 или 8001. Для всех прикладных операций используется префикс `/api/v1`.

1. Вызовите `GET /rooms/2/rates`. У номера 102 отеля «Волга» с 15 июля действует цена 4 200 за ночь.
2. Выполните `POST /bookings` с телом ниже. Ожидается сумма 8 400 за две ночи. Запомните `booking_id` из ответа. Повторный запрос с теми же датами вернёт `409 rooms_unavailable`.
3. Подтвердите бронь через `PATCH /bookings/{id}/decision` с `{"staff_id":1,"decision":"confirmed"}`. В `GET /bookings/{id}/history` появится переход из `pending` в `confirmed`.
4. Вызовите `GET /hotels/1/reports/occupancy` с `date_from=2030-07-14` и `date_to=2030-07-18`. После создания брони по ночам занято 1, 3, 2 и 0 номеров из трёх.
5. Для проверки расчётов по другой брони вызовите `GET /bookings/2/balance`. Стоимость 12 200, оплачено 5 000, остаток 7 200.

```json
{
  "hotel_id": 1, "guest_id": 1, "room_ids": [2], "guest_count": 2,
  "check_in": "2030-07-15", "check_out": "2030-07-17"
}
```

Остановить основную систему с сохранением данных можно через `docker compose down`, отдельный пример — через `docker compose -p booking-demo down`.

## 4. Где искать SQL

| Файл | Содержание |
|---|---|
| [001_schema.sql](src/hotel_booking/migrations/001_schema.sql) | Создание исходной схемы. Разделы 1–5 содержат типы и таблицы, 6–7 индексы, 8–11 функции, представления, триггеры и аудит, 12 импорт, 13 права |
| [002_room_history.sql](src/hotel_booking/migrations/002_room_history.sql) | Изменение заполненной базы. Восстанавливаем дату ввода и проданный тип, задаём ограничения и сохраняем тип при новых продажах. Приводим email к нижнему регистру |
| [queries](src/hotel_booking/repositories/queries) | Десять запросов приложения, в том числе семь отчётов. Параметры `$1`, `$2` и далее передаются через asyncpg |
| [sql](sql) | Наполнение и эксперимент с индексами. Эти файлы выполняются вручную, в миграции не входят |

[Мигратор](src/hotel_booking/migrate.py) фиксирует каждую версию в `schema_migrations` в одной транзакции с её SQL. База со всеми шестью версиями предыдущей редакции сохраняет свою историю, повторно создавать схему не нужно. Если старый запуск остановился между версиями 001 и 005, завершите установку предыдущей редакцией до `006_query_indexes` перед обновлением. Удалять том не требуется.

## 5. Пакетный импорт тарифов

Подготовьте CSV с заголовком `hotel_id,room_number,valid_from,nightly_rate`. Пример строки — `1,102,2031-01-01,4700.00`. Дата начала должна быть не раньше текущего дня. Импорт выполняется владельцем. Путь к файлу задаётся на машине, с которой запускают команду.

```bash
docker compose exec -T db psql -X -U hotel_booking -d hotel_booking -v ON_ERROR_STOP=1 \
  -c "\copy room_rate_import (hotel_id,room_number,valid_from,nightly_rate) FROM STDIN WITH (FORMAT csv, HEADER true)" \
  -c "SELECT * FROM import_room_rates()" \
  -c "SELECT line_no, error FROM room_rate_import WHERE error IS NOT NULL ORDER BY line_no" < rates.csv
```

Временные ошибки в содержимом отдельных строк не мешают загрузке остальных. Исходные текстовые поля и причины отказа доступны в `room_rate_import`.

## 6. Автоматические проверки

Нужны `uv` и отдельный сервер PostgreSQL 16 с правами `CREATEDB` и `CREATEROLE`. Тесты поднимают API и при необходимости воркер, создают отдельную базу на сценарий и удаляют её после проверки. Они задают пароль кластерной роли `hotel_app`, поэтому используйте тестовый сервер отдельно от работающего приложения.

```bash
uv sync --locked
TEST_DATABASE_URL='postgresql:///postgres' uv run --locked pytest
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy
```

Для отдельного теста миграции с сохранением существующих данных укажите `tests_functional/test_migrations.py` после `pytest`. Для проверки генератора — `tests_functional/test_generated_data.py`.
