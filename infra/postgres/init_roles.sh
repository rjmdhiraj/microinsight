#!/usr/bin/env bash
set -e

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-EOSQL
    CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
    CREATE EXTENSION IF NOT EXISTS "pgcrypto";

    DO \$\$
    BEGIN
        IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'microinsight_secdef_owner') THEN
            CREATE ROLE microinsight_secdef_owner WITH NOLOGIN NOINHERIT BYPASSRLS;
        END IF;

        IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'microinsight_migrator') THEN
            CREATE ROLE microinsight_migrator WITH LOGIN PASSWORD '${POSTGRES_MIGRATOR_PASSWORD}' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
        ELSE
            ALTER ROLE microinsight_migrator WITH PASSWORD '${POSTGRES_MIGRATOR_PASSWORD}';
        END IF;

        IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'microinsight_app') THEN
            CREATE ROLE microinsight_app WITH LOGIN PASSWORD '${POSTGRES_APP_PASSWORD}' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
        ELSE
            ALTER ROLE microinsight_app WITH PASSWORD '${POSTGRES_APP_PASSWORD}';
        END IF;
    END
    \$\$;

    GRANT ALL ON DATABASE "$POSTGRES_DB" TO microinsight_migrator;
    GRANT ALL ON SCHEMA public TO microinsight_migrator;
    GRANT ALL ON SCHEMA public TO microinsight_secdef_owner;
    GRANT microinsight_secdef_owner TO microinsight_migrator;
    GRANT microinsight_secdef_owner TO "$POSTGRES_USER";
EOSQL
