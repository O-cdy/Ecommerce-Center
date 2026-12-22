PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS projects (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  enabled INTEGER NOT NULL DEFAULT 1,
  base_currency TEXT NOT NULL DEFAULT 'USD',
  fx_mode TEXT NOT NULL DEFAULT 'system',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sites (
  id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES projects(id),
  brand TEXT NOT NULL,
  region TEXT,
  base_url TEXT NOT NULL,
  form TEXT NOT NULL DEFAULT '独立域',
  currency TEXT,
  enabled INTEGER NOT NULL DEFAULT 0,
  is_shopify INTEGER,
  collect_mode TEXT,
  probe_status TEXT,
  probe_ratio TEXT,
  probe_reason TEXT,
  probe_method TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(project_id, base_url)
);

CREATE INDEX IF NOT EXISTS idx_sites_project ON sites(project_id);

CREATE TABLE IF NOT EXISTS products (
  id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL,
  site_id TEXT NOT NULL REFERENCES sites(id),
  handle TEXT NOT NULL,
  title TEXT,
  vendor TEXT,
  product_type TEXT,
  tags TEXT,
  featured_image TEXT,
  source_url TEXT,
  first_seen_at TEXT,
  updated_at TEXT NOT NULL,
  UNIQUE(site_id, handle)
);

CREATE TABLE IF NOT EXISTS variants (
  id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL,
  site_id TEXT NOT NULL REFERENCES sites(id),
  product_id TEXT NOT NULL REFERENCES products(id),
  source_variant_id TEXT NOT NULL,
  sku TEXT,
  option_values TEXT,
  ever_available INTEGER NOT NULL DEFAULT 0,
  first_seen_at TEXT,
  updated_at TEXT NOT NULL,
  UNIQUE(site_id, source_variant_id)
);

CREATE INDEX IF NOT EXISTS idx_variants_product ON variants(product_id);
CREATE INDEX IF NOT EXISTS idx_variants_project_sku ON variants(project_id, sku);

CREATE TABLE IF NOT EXISTS variant_latest (
  variant_id TEXT PRIMARY KEY REFERENCES variants(id),
  project_id TEXT NOT NULL,
  site_id TEXT NOT NULL,
  price INTEGER NOT NULL,
  compare_at_price INTEGER,
  available INTEGER NOT NULL,
  currency TEXT NOT NULL,
  captured_at TEXT NOT NULL,
  raw_payload_path TEXT,
  source_url TEXT,
  prev_price INTEGER,
  prev_business_date TEXT,
  delta_native INTEGER
);

CREATE INDEX IF NOT EXISTS idx_latest_project_site ON variant_latest(project_id, site_id);
-- idx_latest_project_delta created in migrate_schema after ALTER adds delta_native on old DBs

CREATE TABLE IF NOT EXISTS variant_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  variant_id TEXT NOT NULL REFERENCES variants(id),
  project_id TEXT NOT NULL,
  site_id TEXT NOT NULL,
  event_type TEXT NOT NULL,
  price INTEGER,
  prev_price INTEGER,
  compare_at_price INTEGER,
  available INTEGER,
  currency TEXT,
  captured_at TEXT NOT NULL,
  raw_payload_path TEXT,
  detail TEXT
);

CREATE INDEX IF NOT EXISTS idx_events_project_captured ON variant_events(project_id, captured_at);
CREATE INDEX IF NOT EXISTS idx_events_variant_captured ON variant_events(variant_id, captured_at);

CREATE TABLE IF NOT EXISTS variant_daily (
  variant_id TEXT NOT NULL REFERENCES variants(id),
  project_id TEXT NOT NULL,
  site_id TEXT NOT NULL,
  business_date TEXT NOT NULL,
  min_effective_price INTEGER,
  compare_at_price INTEGER,
  currency TEXT,
  available_any INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL,
  PRIMARY KEY (variant_id, business_date)
);

CREATE INDEX IF NOT EXISTS idx_daily_project_date ON variant_daily(project_id, business_date);
CREATE INDEX IF NOT EXISTS idx_daily_variant_cur_date ON variant_daily(variant_id, currency, business_date);
CREATE INDEX IF NOT EXISTS idx_daily_site_date ON variant_daily(site_id, business_date);
CREATE INDEX IF NOT EXISTS idx_latest_variant ON variant_latest(variant_id);
CREATE INDEX IF NOT EXISTS idx_variants_project ON variants(project_id);
CREATE INDEX IF NOT EXISTS idx_latest_project_captured ON variant_latest(project_id, captured_at DESC);

CREATE TABLE IF NOT EXISTS jobs (
  id TEXT PRIMARY KEY,
  project_id TEXT,
  data_type TEXT NOT NULL,
  status TEXT NOT NULL,
  reason TEXT,
  scope_json TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  started_at TEXT,
  finished_at TEXT,
  products_seen INTEGER,
  variants_seen INTEGER,
  progress_json TEXT
);

CREATE INDEX IF NOT EXISTS idx_jobs_status_created ON jobs(status, created_at);

CREATE TABLE IF NOT EXISTS job_site_runs (
  id TEXT PRIMARY KEY,
  job_id TEXT NOT NULL REFERENCES jobs(id),
  site_id TEXT NOT NULL,
  status TEXT NOT NULL,
  pages_fetched INTEGER,
  variants_seen INTEGER,
  http_status INTEGER,
  error_message TEXT,
  retry_after_s REAL,
  started_at TEXT,
  finished_at TEXT,
  duration_ms INTEGER,
  UNIQUE(job_id, site_id)
);

CREATE INDEX IF NOT EXISTS idx_job_site_runs_job ON job_site_runs(job_id);
CREATE INDEX IF NOT EXISTS idx_job_site_runs_site_finished ON job_site_runs(site_id, finished_at);

CREATE TABLE IF NOT EXISTS collect_settings (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  daily_hour INTEGER NOT NULL DEFAULT 9,
  daily_minute INTEGER NOT NULL DEFAULT 0,
  profile TEXT NOT NULL DEFAULT 'balanced',
  catch_up TEXT NOT NULL DEFAULT 'once_if_missed',
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS fx_rates (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  version TEXT NOT NULL,
  base_currency TEXT NOT NULL,
  rates_json TEXT NOT NULL,
  source TEXT NOT NULL,
  as_of_date TEXT,
  created_at TEXT NOT NULL
);
