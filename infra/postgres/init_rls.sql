-- PostgreSQL Role Initialization for MicroInsight
-- Executed on database container startup. Keeps ONLY role creation.

CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'microinsight_secdef_owner') THEN
        CREATE ROLE microinsight_secdef_owner WITH NOLOGIN NOINHERIT BYPASSRLS;
    END IF;

    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'microinsight_migrator') THEN
        CREATE ROLE microinsight_migrator WITH LOGIN PASSWORD 'microinsight_migrator_pwd' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
    END IF;

    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'microinsight_app') THEN
        CREATE ROLE microinsight_app WITH LOGIN PASSWORD 'microinsight_app_pwd' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
    END IF;
END
$$;

GRANT ALL ON SCHEMA public TO microinsight_migrator;
GRANT ALL ON SCHEMA public TO microinsight_secdef_owner;
GRANT microinsight_secdef_owner TO microinsight_migrator;
