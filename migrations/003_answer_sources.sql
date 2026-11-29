CREATE TABLE answer_sources (
  message_id TEXT NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
  version_id TEXT NOT NULL REFERENCES versions(id) ON DELETE CASCADE,
  PRIMARY KEY (message_id, version_id)
);
CREATE INDEX answer_sources_version ON answer_sources(version_id);
