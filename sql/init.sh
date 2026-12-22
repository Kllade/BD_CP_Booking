#!/bin/bash
# Выполняется один раз, когда PostgreSQL создаёт пустую базу.
set -e

for migration in /migrations/*.sql; do
    psql -X -v ON_ERROR_STOP=1 -1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f "$migration"
done

psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" <<'SQL'
\getenv app_password APP_DB_PASSWORD
ALTER ROLE hotel_app LOGIN PASSWORD :'app_password';
SQL
