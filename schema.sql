CREATE TABLE IF NOT EXISTS users (
  id TEXT PRIMARY KEY,
  username TEXT NOT NULL UNIQUE,
  display_name TEXT NOT NULL,
  password_hash TEXT NOT NULL,
  referral_source TEXT NOT NULL,
  join_reason TEXT NOT NULL,
  register_ip TEXT NOT NULL DEFAULT '',
  register_location TEXT NOT NULL DEFAULT '',
  register_user_agent TEXT NOT NULL DEFAULT '',
  last_login_ip TEXT NOT NULL DEFAULT '',
  last_login_at TEXT NOT NULL DEFAULT '',
  role TEXT NOT NULL DEFAULT 'member',
  status TEXT NOT NULL DEFAULT 'pending',
  is_super_admin INTEGER NOT NULL DEFAULT 0,
  created_at TEXT DEFAULT (datetime('now', '+8 hours')),
  updated_at TEXT DEFAULT (datetime('now', '+8 hours'))
);

CREATE TABLE IF NOT EXISTS sessions (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL,
  token_hash TEXT NOT NULL UNIQUE,
  expires_at INTEGER NOT NULL,
  created_at TEXT DEFAULT (datetime('now', '+8 hours')),
  FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_sessions_user_id ON sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_sessions_expires_at ON sessions(expires_at);

CREATE TABLE IF NOT EXISTS projects (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL,
  module TEXT NOT NULL,
  title TEXT NOT NULL,
  content TEXT NOT NULL DEFAULT '{}',
  created_at TEXT DEFAULT (datetime('now', '+8 hours')),
  updated_at TEXT DEFAULT (datetime('now', '+8 hours')),
  FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_projects_user_id ON projects(user_id);

CREATE TABLE IF NOT EXISTS gpx_records (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL,
  title TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '',
  gpx_r2_key TEXT NOT NULL,
  stats_json TEXT NOT NULL DEFAULT '{}',
  waypoints_json TEXT NOT NULL DEFAULT '[]',
  annotations_json TEXT NOT NULL DEFAULT '[]',
  image_keys_json TEXT NOT NULL DEFAULT '[]',
  photo_count INTEGER NOT NULL DEFAULT 0,
  distance_km REAL NOT NULL DEFAULT 0,
  ascent_m REAL NOT NULL DEFAULT 0,
  created_at TEXT DEFAULT (datetime('now', '+8 hours')),
  updated_at TEXT DEFAULT (datetime('now', '+8 hours')),
  FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_gpx_records_updated_at ON gpx_records(updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_gpx_records_user_id ON gpx_records(user_id);

CREATE TABLE IF NOT EXISTS topo_records (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL,
  title TEXT NOT NULL,
  note TEXT NOT NULL DEFAULT '',
  items_json TEXT NOT NULL DEFAULT '[]',
  waterfall_count INTEGER NOT NULL DEFAULT 0,
  max_drop_m REAL NOT NULL DEFAULT 0,
  suggested_rope_m REAL NOT NULL DEFAULT 0,
  created_at TEXT DEFAULT (datetime('now', '+8 hours')),
  updated_at TEXT DEFAULT (datetime('now', '+8 hours')),
  FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_topo_records_updated_at ON topo_records(updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_topo_records_user_id ON topo_records(user_id);

CREATE TABLE IF NOT EXISTS sunriver_records (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL,
  title TEXT NOT NULL,
  note TEXT NOT NULL DEFAULT '',
  start_date TEXT NOT NULL DEFAULT '',
  days_json TEXT NOT NULL DEFAULT '[]',
  day_count INTEGER NOT NULL DEFAULT 0,
  total_sunriver_mins INTEGER NOT NULL DEFAULT 0,
  total_walking_mins INTEGER NOT NULL DEFAULT 0,
  centuples_json TEXT NOT NULL DEFAULT '[]',
  created_at TEXT DEFAULT (datetime('now', '+8 hours')),
  updated_at TEXT DEFAULT (datetime('now', '+8 hours')),
  FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_sunriver_records_updated_at ON sunriver_records(updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_sunriver_records_user_id ON sunriver_records(user_id);

CREATE TABLE IF NOT EXISTS segment_landmarks (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  route_name TEXT NOT NULL DEFAULT '',
  sunriver_name TEXT NOT NULL DEFAULT '',
  lat REAL NOT NULL,
  lon REAL NOT NULL,
  ele_m REAL NOT NULL DEFAULT 0,
  radius_m INTEGER NOT NULL DEFAULT 45,
  category TEXT NOT NULL DEFAULT 'general',
  note TEXT NOT NULL DEFAULT '',
  created_by TEXT NOT NULL,
  created_at TEXT DEFAULT (datetime('now', '+8 hours')),
  updated_at TEXT DEFAULT (datetime('now', '+8 hours')),
  FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_segment_landmarks_route ON segment_landmarks(route_name);
CREATE INDEX IF NOT EXISTS idx_segment_landmarks_sunriver ON segment_landmarks(sunriver_name);

CREATE TABLE IF NOT EXISTS segment_samples (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL,
  batch_id TEXT NOT NULL DEFAULT '',
  source_filename TEXT NOT NULL DEFAULT '',
  from_landmark_id TEXT NOT NULL,
  to_landmark_id TEXT NOT NULL,
  distance_m REAL NOT NULL,
  ascent_m REAL NOT NULL DEFAULT 0,
  descent_m REAL NOT NULL DEFAULT 0,
  moving_seconds INTEGER NOT NULL,
  elapsed_seconds INTEGER NOT NULL,
  paused_seconds INTEGER NOT NULL DEFAULT 0,
  recorded_at TEXT NOT NULL DEFAULT '',
  note TEXT NOT NULL DEFAULT '',
  created_at TEXT DEFAULT (datetime('now', '+8 hours')),
  FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
  FOREIGN KEY (from_landmark_id) REFERENCES segment_landmarks(id) ON DELETE CASCADE,
  FOREIGN KEY (to_landmark_id) REFERENCES segment_landmarks(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_segment_samples_pair ON segment_samples(from_landmark_id, to_landmark_id);
CREATE INDEX IF NOT EXISTS idx_segment_samples_user ON segment_samples(user_id);

CREATE TABLE IF NOT EXISTS segment_tracks (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL,
  title TEXT NOT NULL,
  route_name TEXT NOT NULL DEFAULT '',
  source_filename TEXT NOT NULL DEFAULT '',
  recorded_at TEXT NOT NULL DEFAULT '',
  note TEXT NOT NULL DEFAULT '',
  min_lat REAL NOT NULL,
  max_lat REAL NOT NULL,
  min_lon REAL NOT NULL,
  max_lon REAL NOT NULL,
  total_distance_m REAL NOT NULL DEFAULT 0,
  total_ascent_m REAL NOT NULL DEFAULT 0,
  total_descent_m REAL NOT NULL DEFAULT 0,
  total_moving_seconds INTEGER NOT NULL DEFAULT 0,
  total_elapsed_seconds INTEGER NOT NULL DEFAULT 0,
  total_paused_seconds INTEGER NOT NULL DEFAULT 0,
  point_count INTEGER NOT NULL DEFAULT 0,
  preview_coords_json TEXT NOT NULL DEFAULT '[]',
  created_at TEXT DEFAULT (datetime('now', '+8 hours')),
  FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_segment_tracks_bbox ON segment_tracks(min_lat, max_lat, min_lon, max_lon);
CREATE INDEX IF NOT EXISTS idx_segment_tracks_user ON segment_tracks(user_id);
CREATE INDEX IF NOT EXISTS idx_segment_tracks_created ON segment_tracks(created_at DESC);

CREATE TABLE IF NOT EXISTS segment_track_points (
  track_id TEXT PRIMARY KEY,
  points_json TEXT NOT NULL,
  FOREIGN KEY (track_id) REFERENCES segment_tracks(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS user_profiles (
  user_id TEXT PRIMARY KEY,
  avatar_r2_key TEXT NOT NULL DEFAULT '',
  real_name TEXT NOT NULL DEFAULT '',
  gender TEXT NOT NULL DEFAULT '',
  birth_date TEXT NOT NULL DEFAULT '',
  nationality TEXT NOT NULL DEFAULT '',
  id_number TEXT NOT NULL DEFAULT '',
  email TEXT NOT NULL DEFAULT '',
  phone TEXT NOT NULL DEFAULT '',
  address TEXT NOT NULL DEFAULT '',
  emergency_contact_name TEXT NOT NULL DEFAULT '',
  emergency_contact_relation TEXT NOT NULL DEFAULT '',
  emergency_contact_phone TEXT NOT NULL DEFAULT '',
  blood_type TEXT NOT NULL DEFAULT '',
  medical_note TEXT NOT NULL DEFAULT '',
  safety_note TEXT NOT NULL DEFAULT '',
  updated_at TEXT DEFAULT (datetime('now', '+8 hours')),
  FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS user_profile_logs (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL,
  username TEXT NOT NULL,
  old_display_name TEXT NOT NULL DEFAULT '',
  new_display_name TEXT NOT NULL DEFAULT '',
  changes_json TEXT NOT NULL DEFAULT '[]',
  created_at TEXT DEFAULT (datetime('now', '+8 hours')),
  FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_user_profile_logs_user ON user_profile_logs(user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_user_profile_logs_created ON user_profile_logs(created_at DESC);

CREATE TABLE IF NOT EXISTS user_weather_history (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL,
  label TEXT NOT NULL,
  lat REAL NOT NULL,
  lon REAL NOT NULL,
  updated_at TEXT DEFAULT (datetime('now', '+8 hours')),
  FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_user_weather_history_user ON user_weather_history(user_id, updated_at DESC);

CREATE TABLE IF NOT EXISTS feedback_reports (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL,
  category TEXT NOT NULL DEFAULT 'bug',
  subject TEXT NOT NULL,
  page_name TEXT NOT NULL,
  feature_name TEXT NOT NULL DEFAULT '',
  content TEXT NOT NULL,
  image_keys_json TEXT NOT NULL DEFAULT '[]',
  status TEXT NOT NULL DEFAULT 'pending',
  admin_reply TEXT NOT NULL DEFAULT '',
  messages_json TEXT NOT NULL DEFAULT '[]',
  replied_by TEXT NOT NULL DEFAULT '',
  replied_at TEXT NOT NULL DEFAULT '',
  created_at TEXT DEFAULT (datetime('now', '+8 hours')),
  updated_at TEXT DEFAULT (datetime('now', '+8 hours')),
  FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_feedback_reports_user_created ON feedback_reports(user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_feedback_reports_status_created ON feedback_reports(status, created_at DESC);

CREATE TABLE IF NOT EXISTS segment_plan_records (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL,
  title TEXT NOT NULL,
  note TEXT NOT NULL DEFAULT '',
  start_date TEXT NOT NULL DEFAULT '',
  days_json TEXT NOT NULL DEFAULT '[]',
  day_count INTEGER NOT NULL DEFAULT 0,
  segment_count INTEGER NOT NULL DEFAULT 0,
  total_base_mins INTEGER NOT NULL DEFAULT 0,
  total_walking_mins INTEGER NOT NULL DEFAULT 0,
  total_distance_km REAL NOT NULL DEFAULT 0,
  total_ascent_m INTEGER NOT NULL DEFAULT 0,
  total_descent_m INTEGER NOT NULL DEFAULT 0,
  created_at TEXT DEFAULT (datetime('now', '+8 hours')),
  updated_at TEXT DEFAULT (datetime('now', '+8 hours')),
  FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_segment_plan_records_updated_at ON segment_plan_records(updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_segment_plan_records_user_id ON segment_plan_records(user_id);

CREATE TABLE IF NOT EXISTS app_settings (
  key TEXT PRIMARY KEY,
  value_json TEXT NOT NULL DEFAULT '{}',
  updated_by TEXT NOT NULL DEFAULT '',
  updated_at TEXT DEFAULT (datetime('now', '+8 hours'))
);

CREATE TABLE IF NOT EXISTS tech_notes (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL,
  title TEXT NOT NULL,
  category TEXT NOT NULL DEFAULT '未分類',
  tags_json TEXT NOT NULL DEFAULT '[]',
  summary TEXT NOT NULL DEFAULT '',
  content_md TEXT NOT NULL DEFAULT '',
  image_keys_json TEXT NOT NULL DEFAULT '[]',
  visibility TEXT NOT NULL DEFAULT 'private',
  created_at TEXT DEFAULT (datetime('now', '+8 hours')),
  updated_at TEXT DEFAULT (datetime('now', '+8 hours')),
  FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_tech_notes_user_updated ON tech_notes(user_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_tech_notes_visibility_updated ON tech_notes(visibility, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_tech_notes_category ON tech_notes(category);

CREATE TABLE IF NOT EXISTS tech_note_shares (
  note_id TEXT NOT NULL,
  target_user_id TEXT NOT NULL,
  created_at TEXT DEFAULT (datetime('now', '+8 hours')),
  PRIMARY KEY (note_id, target_user_id),
  FOREIGN KEY (note_id) REFERENCES tech_notes(id) ON DELETE CASCADE,
  FOREIGN KEY (target_user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_tech_note_shares_target ON tech_note_shares(target_user_id, note_id);

CREATE TABLE IF NOT EXISTS tech_note_share_groups (
  id TEXT PRIMARY KEY,
  owner_id TEXT NOT NULL,
  name TEXT NOT NULL,
  member_ids_json TEXT NOT NULL DEFAULT '[]',
  created_at TEXT DEFAULT (datetime('now', '+8 hours')),
  updated_at TEXT DEFAULT (datetime('now', '+8 hours')),
  FOREIGN KEY (owner_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_tech_note_groups_owner ON tech_note_share_groups(owner_id, updated_at DESC);

CREATE TABLE IF NOT EXISTS tech_note_group_shares (
  note_id TEXT NOT NULL,
  group_id TEXT NOT NULL,
  created_at TEXT DEFAULT (datetime('now', '+8 hours')),
  PRIMARY KEY (note_id, group_id),
  FOREIGN KEY (note_id) REFERENCES tech_notes(id) ON DELETE CASCADE,
  FOREIGN KEY (group_id) REFERENCES tech_note_share_groups(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_tech_note_group_shares_group ON tech_note_group_shares(group_id, note_id);

CREATE TABLE IF NOT EXISTS rate_limits (
  bucket_key TEXT PRIMARY KEY,
  count INTEGER NOT NULL DEFAULT 0,
  reset_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_rate_limits_reset_at ON rate_limits(reset_at);

CREATE TABLE IF NOT EXISTS weather_snapshots (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL,
  title TEXT NOT NULL,
  stage_tag TEXT NOT NULL DEFAULT '',
  location_label TEXT NOT NULL DEFAULT '',
  lat REAL,
  lon REAL,
  elevation_m REAL,
  note TEXT NOT NULL DEFAULT '',
  point_data_json TEXT NOT NULL DEFAULT '{}',
  catchment_json TEXT NOT NULL DEFAULT '{}',
  models_data_json TEXT NOT NULL DEFAULT '{}',
  chart_items_json TEXT NOT NULL DEFAULT '[]',
  image_keys_json TEXT NOT NULL DEFAULT '[]',
  chart_count INTEGER NOT NULL DEFAULT 0,
  captured_at TEXT DEFAULT (datetime('now', '+8 hours')),
  updated_at TEXT DEFAULT (datetime('now', '+8 hours')),
  FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_weather_snapshots_user_time ON weather_snapshots(user_id, captured_at DESC);