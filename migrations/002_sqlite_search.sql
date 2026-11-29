CREATE VIRTUAL TABLE chunk_fts USING fts5(chunk_id UNINDEXED, terms, tokenize='unicode61');
CREATE TRIGGER chunks_search_insert AFTER INSERT ON chunks BEGIN
  INSERT INTO chunk_fts(chunk_id, terms) VALUES (new.id, new.terms);
END;
CREATE TRIGGER chunks_search_delete AFTER DELETE ON chunks BEGIN
  DELETE FROM chunk_fts WHERE chunk_id=old.id;
END;
