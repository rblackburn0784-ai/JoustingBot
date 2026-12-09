ALTER TABLE invitations ADD COLUMN admin_ref uuid UNIQUE DEFAULT gen_random_uuid() NOT NULL;
ALTER TABLE knights ADD COLUMN last_respec_at timestamptz;
CREATE INDEX admin_audit_recent ON admin_audit(created_at DESC,id DESC);
