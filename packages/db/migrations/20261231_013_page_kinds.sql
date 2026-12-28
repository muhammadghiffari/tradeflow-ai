-- What each page of the stored file is, in page order: text or image, recorded while extraction reads the file.
ALTER TABLE documents ADD COLUMN page_kinds jsonb;
