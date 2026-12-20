-- Run after load_data.py. Prepares the database for GeoServer (Phase 5).

-- 1. simplified geometry for the web (about 200 m tolerance)
UPDATE districts SET geom_web = ST_Multi(ST_SimplifyPreserveTopology(geom, 0.002));

-- 2. one row per district per month, with geometry: GeoServer publishes this
--    as a time-enabled layer (WMS ...&TIME=2019-06-01)
CREATE OR REPLACE VIEW v_drought_map AS
SELECT s.district_id, d.name, d.province, s.month,
       s.drought_score, s.drought_class, s.n_components,
       e.population_2020, e.cropland_km2,
       d.geom_web AS geom
FROM drought_status s
JOIN districts d USING (district_id)
LEFT JOIN exposure e USING (district_id);

-- 3. read-only user for GeoServer (change the password)
DO $$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'geoserver_ro') THEN
    CREATE ROLE geoserver_ro LOGIN PASSWORD 'change_me' NOSUPERUSER INHERIT NOCREATEDB NOCREATEROLE NOREPLICATION;
  END IF;
END $$;
GRANT USAGE ON SCHEMA public TO geoserver_ro;
GRANT SELECT ON v_drought_map, districts, drought_events, exposure TO geoserver_ro;

-- 4. checks
SELECT count(*) AS districts FROM districts;
SELECT count(*) AS invalid_geometries FROM districts WHERE NOT ST_IsValid(geom);
SELECT drought_class, count(*) FROM drought_status GROUP BY 1 ORDER BY 1;
