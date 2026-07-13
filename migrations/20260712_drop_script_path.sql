-- The EXTERNAL_SCRIPT connection type was retired; the column is unused.
-- Requires SQLite 3.35+ (bundled with Python 3.10 and later).
ALTER TABLE systems DROP COLUMN script_path;
