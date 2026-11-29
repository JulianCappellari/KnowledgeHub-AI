-- Discrepancy notices are stored apart from the answer so the interface can present them distinctly.
ALTER TABLE messages ADD COLUMN notice TEXT NOT NULL DEFAULT '';
