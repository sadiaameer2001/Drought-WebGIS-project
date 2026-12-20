-- primary keys already index (district_id, month), so only extra indexes here
CREATE INDEX IF NOT EXISTS idx_districts_geom    ON districts USING GIST (geom);
CREATE INDEX IF NOT EXISTS idx_districts_geomweb ON districts USING GIST (geom_web);
CREATE INDEX IF NOT EXISTS idx_reports_geom      ON field_reports USING GIST (geom);
CREATE INDEX IF NOT EXISTS idx_ds_month          ON drought_status (month);
CREATE INDEX IF NOT EXISTS idx_events_d          ON drought_events (district_id);
