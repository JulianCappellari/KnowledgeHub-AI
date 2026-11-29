CREATE TABLE users (
  id TEXT PRIMARY KEY,
  username TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,
  operator INTEGER NOT NULL CHECK (operator IN (0, 1))
);
CREATE TABLE sessions (
  token_hash TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  expires DOUBLE PRECISION NOT NULL
);
CREATE INDEX sessions_expires ON sessions(expires);
CREATE TABLE login_limits (
  name TEXT PRIMARY KEY,
  attempts INTEGER NOT NULL,
  expires DOUBLE PRECISION NOT NULL
);
CREATE TABLE workspaces (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  created DOUBLE PRECISION NOT NULL
);
CREATE TABLE memberships (
  workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
  user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  role TEXT NOT NULL CHECK (role IN ('admin','editor','reader','auditor')),
  PRIMARY KEY (workspace_id, user_id)
);
CREATE INDEX membership_user ON memberships(user_id);
CREATE TABLE documents (
  id TEXT PRIMARY KEY,
  workspace_id TEXT NOT NULL REFERENCES workspaces(id),
  title TEXT NOT NULL,
  category TEXT NOT NULL,
  active_version_id TEXT,
  retired INTEGER NOT NULL DEFAULT 0,
  created DOUBLE PRECISION NOT NULL
);
CREATE INDEX documents_workspace ON documents(workspace_id, retired);
CREATE TABLE versions (
  id TEXT PRIMARY KEY,
  document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
  ordinal INTEGER NOT NULL,
  filename TEXT NOT NULL,
  sha256 TEXT NOT NULL,
  size_bytes INTEGER NOT NULL,
  original BYTEA NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('pending','parsing','indexing','ready','retired','failed','cancelled')),
  model_id TEXT,
  page_count INTEGER NOT NULL DEFAULT 0,
  error TEXT,
  created DOUBLE PRECISION NOT NULL,
  UNIQUE(document_id, sha256),
  UNIQUE(document_id, ordinal)
);
CREATE TABLE pages (
  version_id TEXT NOT NULL REFERENCES versions(id) ON DELETE CASCADE,
  page INTEGER NOT NULL CHECK (page > 0),
  text TEXT NOT NULL,
  PRIMARY KEY (version_id, page)
);
CREATE TABLE chunks (
  id TEXT PRIMARY KEY,
  version_id TEXT NOT NULL,
  page INTEGER NOT NULL,
  start_offset INTEGER NOT NULL,
  end_offset INTEGER NOT NULL CHECK (end_offset > start_offset),
  text TEXT NOT NULL,
  terms TEXT NOT NULL,
  FOREIGN KEY (version_id, page) REFERENCES pages(version_id, page) ON DELETE CASCADE,
  UNIQUE(version_id, page, start_offset)
);
CREATE TABLE embeddings (
  chunk_id TEXT PRIMARY KEY REFERENCES chunks(id) ON DELETE CASCADE,
  model_id TEXT NOT NULL,
  dimensions INTEGER NOT NULL CHECK (dimensions > 0),
  value __VECTOR__ NOT NULL
);
CREATE INDEX embeddings_model ON embeddings(model_id, dimensions);
CREATE TABLE conversations (
  id TEXT PRIMARY KEY,
  workspace_id TEXT NOT NULL REFERENCES workspaces(id),
  user_id TEXT NOT NULL REFERENCES users(id),
  title TEXT NOT NULL,
  created DOUBLE PRECISION NOT NULL
);
CREATE INDEX conversation_owner ON conversations(workspace_id, user_id, created);
CREATE TABLE messages (
  id TEXT PRIMARY KEY,
  conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
  role TEXT NOT NULL CHECK (role IN ('user','assistant')),
  content TEXT NOT NULL,
  outcome TEXT NOT NULL,
  created DOUBLE PRECISION NOT NULL
);
CREATE INDEX conversation_messages ON messages(conversation_id, created);
CREATE TABLE citations (
  message_id TEXT NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
  chunk_id TEXT NOT NULL REFERENCES chunks(id) ON DELETE CASCADE,
  quote TEXT NOT NULL,
  position INTEGER NOT NULL,
  PRIMARY KEY (message_id, chunk_id)
);
CREATE INDEX citation_chunk ON citations(chunk_id);
CREATE TABLE jobs (
  id TEXT PRIMARY KEY,
  workspace_id TEXT NOT NULL REFERENCES workspaces(id),
  actor TEXT NOT NULL REFERENCES users(id),
  kind TEXT NOT NULL CHECK (kind IN ('ingest','chat','eval')),
  version_id TEXT REFERENCES versions(id) ON DELETE CASCADE,
  conversation_id TEXT REFERENCES conversations(id) ON DELETE CASCADE,
  message_id TEXT REFERENCES messages(id) ON DELETE CASCADE,
  result_id TEXT,
  payload TEXT NOT NULL DEFAULT '{}',
  status TEXT NOT NULL CHECK (status IN ('queued','running','succeeded','failed','cancelled')),
  phase TEXT NOT NULL DEFAULT 'queued',
  seq INTEGER NOT NULL DEFAULT 1,
  attempts INTEGER NOT NULL DEFAULT 0,
  lease_owner TEXT,
  lease_until DOUBLE PRECISION,
  available DOUBLE PRECISION NOT NULL,
  error TEXT,
  created DOUBLE PRECISION NOT NULL,
  UNIQUE(version_id)
);
CREATE INDEX jobs_queue ON jobs(status, available, created);
CREATE INDEX jobs_workspace ON jobs(workspace_id, created);
CREATE INDEX jobs_conversation ON jobs(conversation_id, status);
CREATE TABLE audit (
  id TEXT PRIMARY KEY,
  workspace_id TEXT NOT NULL REFERENCES workspaces(id),
  actor TEXT NOT NULL REFERENCES users(id),
  action TEXT NOT NULL,
  object_id TEXT NOT NULL,
  created DOUBLE PRECISION NOT NULL
);
CREATE INDEX audit_workspace ON audit(workspace_id, created);
CREATE TABLE eval_runs (
  id TEXT PRIMARY KEY,
  workspace_id TEXT NOT NULL REFERENCES workspaces(id),
  job_id TEXT NOT NULL UNIQUE REFERENCES jobs(id),
  dataset TEXT NOT NULL,
  model TEXT NOT NULL,
  report TEXT NOT NULL,
  created DOUBLE PRECISION NOT NULL
);
CREATE INDEX eval_workspace ON eval_runs(workspace_id, created);
