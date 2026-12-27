-- What makes a scan or photo hard to read, and what helps, measured at the upload. Null for a good one and for typed pages.
ALTER TABLE documents ADD COLUMN warning text;
