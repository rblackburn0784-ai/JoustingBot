-- Keep consumed invitations reserved to the approved recipient reference.
-- Expired unused invites must be explicitly revoked before replacement.
CREATE UNIQUE INDEX invitations_recipient_once
    ON invitations (lower(btrim(recipient_reference)))
    WHERE revoked_at IS NULL;
ALTER TABLE link_tokens ADD COLUMN direction text NOT NULL DEFAULT 'discord'
    CHECK (direction IN ('discord','web'));
