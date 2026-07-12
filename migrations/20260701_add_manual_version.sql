-- Adds support for systems managed manually from the Atlas administration UI.
-- Existing rows remain compatible because the field is nullable.
ALTER TABLE systems ADD COLUMN manual_version VARCHAR(255);
