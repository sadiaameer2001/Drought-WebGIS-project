CREATE TABLE districts (
  district_id TEXT PRIMARY KEY,         -- district pcode, e.g. PAK.001.001.001
  name TEXT NOT NULL,
  province TEXT,
  geom GEOMETRY(MultiPolygon, 4326),
  geom_web GEOMETRY(MultiPolygon, 4326)   -- simplified copy for fast web maps
);

CREATE TABLE rainfall_monthly (
  district_id TEXT REFERENCES districts(district_id),
  month DATE NOT NULL, rain_mm REAL, spi_1 REAL, spi_3 REAL, spi_6 REAL,
  PRIMARY KEY (district_id, month)
);

CREATE TABLE vegetation_monthly (
  district_id TEXT REFERENCES districts(district_id),
  month DATE NOT NULL, ndvi REAL, lst_c REAL, vci REAL, tci REAL, vhi REAL, lst_anomaly_z REAL,
  PRIMARY KEY (district_id, month)
);

CREATE TABLE soil_moisture_monthly (
  district_id TEXT REFERENCES districts(district_id),
  month DATE NOT NULL, sm_surface REAL, sm_rootzone REAL, sm_anomaly_z REAL,
  PRIMARY KEY (district_id, month)
);

CREATE TABLE drought_status (
  district_id TEXT REFERENCES districts(district_id),
  month DATE NOT NULL,
  drought_score REAL CHECK (drought_score BETWEEN 0 AND 100),
  drought_class TEXT CHECK (drought_class IN ('No drought','Mild','Moderate','Severe','Extreme')),
  n_components INT,
  PRIMARY KEY (district_id, month)
);

CREATE TABLE exposure (
  district_id TEXT PRIMARY KEY REFERENCES districts(district_id),
  area_km2 REAL, population_2020 REAL, cropland_km2 REAL
);

CREATE TABLE drought_events (
  event_id SERIAL PRIMARY KEY,
  district_id TEXT REFERENCES districts(district_id),
  start_month DATE, end_month DATE, duration_months INT,
  mean_score REAL, peak_score REAL, peak_month DATE
);

CREATE TABLE ai_summaries (
  district_id TEXT REFERENCES districts(district_id),
  month DATE NOT NULL, summary TEXT, created_at TIMESTAMP DEFAULT now(),
  PRIMARY KEY (district_id, month)
);

CREATE TABLE chat_logs (
  id SERIAL PRIMARY KEY,
  question TEXT, generated_sql TEXT, answer TEXT,
  created_at TIMESTAMP DEFAULT now()
);

CREATE TABLE field_reports (
  id SERIAL PRIMARY KEY,
  geom GEOMETRY(Point, 4326),
  note TEXT, photo_path TEXT,
  approved BOOLEAN DEFAULT false,
  created_at TIMESTAMP DEFAULT now()
);