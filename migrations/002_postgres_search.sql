ALTER TABLE chunks ADD COLUMN terms_vector TSVECTOR
  GENERATED ALWAYS AS (to_tsvector('simple', terms)) STORED;
CREATE INDEX chunks_fts ON chunks USING GIN(terms_vector);
