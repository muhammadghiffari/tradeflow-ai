-- One source page per raw list element, before canonicalization or human edits.
ALTER TABLE fields ADD COLUMN origins jsonb;
