-- Run once in pgAdmin on the "drought" database, as the postgres user.
-- Creates a read-only login for the "Ask the data" chat.
-- It can read only the data tables (not the map geometry, not chat logs or field reports).
-- Change PASSWORD, then put the same one in .env as ASK_DATABASE_URL.

CREATE ROLE ask_ro LOGIN PASSWORD 'change_me';
ALTER ROLE ask_ro SET default_transaction_read_only = on;
ALTER ROLE ask_ro SET statement_timeout = '5s';

GRANT CONNECT ON DATABASE drought TO ask_ro;
GRANT USAGE ON SCHEMA public TO ask_ro;

GRANT SELECT (district_id, name, province) ON public.districts TO ask_ro;
GRANT SELECT ON public.exposure, public.drought_status, public.rainfall_monthly,
                public.vegetation_monthly, public.soil_moisture_monthly,
                public.drought_events TO ask_ro;

-- .env line:
-- ASK_DATABASE_URL=postgresql://ask_ro:change_this_password@localhost:5432/drought
