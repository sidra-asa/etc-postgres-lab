#!/usr/bin/env bash
set -euo pipefail
for table in m03a m05a; do
    gzip -dc "/opt/etc-data/${table}.csv.gz" | psql -X -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" -c "COPY ${table} FROM STDIN WITH (FORMAT csv)"
done
psql -X -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" -f /opt/lab/sql/00-validate.sql
psql -X -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" -c 'VACUUM (ANALYZE) m03a, m05a;'

touch "$PGDATA/.etc-lab-ready"
