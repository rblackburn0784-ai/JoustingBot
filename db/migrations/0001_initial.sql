-- v2.9.8a: fresh shared realm foundation. No legacy JSON import.
CREATE TABLE accounts (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    player_id text UNIQUE CHECK (player_id ~ '^[a-z0-9_]{3,24}$'),
    password_hash text,
    discord_id text UNIQUE CHECK (discord_id ~ '^[1-9][0-9]{0,19}$'),
    role text NOT NULL DEFAULT 'player' CHECK (role IN ('player','admin')),
    status text NOT NULL DEFAULT 'active' CHECK (status IN ('active','suspended')),
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK ((player_id IS NULL) = (password_hash IS NULL)),
    CHECK (player_id IS NOT NULL OR discord_id IS NOT NULL)
);
CREATE TABLE invitations (
    digest text PRIMARY KEY CHECK (digest ~ '^[0-9a-f]{64}$'),
    issued_by bigint NOT NULL REFERENCES accounts(id),
    recipient_reference text NOT NULL CHECK (length(recipient_reference) BETWEEN 1 AND 200),
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL,
    revoked_at timestamptz,
    consumed_at timestamptz,
    consumed_by bigint UNIQUE REFERENCES accounts(id),
    CHECK (expires_at > created_at),
    CHECK ((consumed_at IS NULL) = (consumed_by IS NULL)),
    CHECK (consumed_at IS NULL OR (consumed_at >= created_at AND consumed_at < expires_at AND revoked_at IS NULL))
);
CREATE INDEX invitations_expiry ON invitations(expires_at) WHERE consumed_at IS NULL AND revoked_at IS NULL;
CREATE TABLE reset_requests (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    account_id bigint NOT NULL REFERENCES accounts(id),
    requested_at timestamptz NOT NULL DEFAULT now(),
    state text NOT NULL DEFAULT 'pending' CHECK (state IN ('pending','approved','denied','cancelled')),
    decided_by bigint REFERENCES accounts(id),
    decided_at timestamptz,
    CHECK ((decided_by IS NULL) = (decided_at IS NULL)),
    CHECK ((state = 'pending') = (decided_at IS NULL)),
    UNIQUE (id, account_id)
);
CREATE UNIQUE INDEX reset_one_pending ON reset_requests(account_id) WHERE state = 'pending';
CREATE TABLE password_reset_tokens (
    digest text PRIMARY KEY CHECK (digest ~ '^[0-9a-f]{64}$'),
    request_id bigint NOT NULL UNIQUE,
    account_id bigint NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL,
    consumed_at timestamptz,
    revoked_at timestamptz,
    FOREIGN KEY (request_id,account_id) REFERENCES reset_requests(id,account_id),
    CHECK (expires_at > created_at),
    CHECK (consumed_at IS NULL OR (consumed_at >= created_at AND consumed_at < expires_at AND revoked_at IS NULL))
);
CREATE TABLE sessions (
    digest text PRIMARY KEY CHECK (digest ~ '^[0-9a-f]{64}$'),
    account_id bigint NOT NULL REFERENCES accounts(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL,
    revoked_at timestamptz,
    CHECK (expires_at > created_at)
);
CREATE INDEX sessions_account ON sessions(account_id);
CREATE TABLE link_tokens (
    digest text PRIMARY KEY CHECK (digest ~ '^[0-9a-f]{64}$'),
    account_id bigint NOT NULL REFERENCES accounts(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL,
    consumed_at timestamptz,
    revoked_at timestamptz,
    CHECK (expires_at > created_at),
    CHECK (consumed_at IS NULL OR (consumed_at >= created_at AND consumed_at < expires_at AND revoked_at IS NULL))
);
CREATE TABLE realms (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    slug text NOT NULL UNIQUE,
    name text NOT NULL
);
INSERT INTO realms(slug,name) VALUES ('grand-lists','The Grand Lists');
CREATE TABLE knights (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    account_id bigint NOT NULL UNIQUE REFERENCES accounts(id),
    realm_id bigint NOT NULL REFERENCES realms(id),
    name text NOT NULL CHECK (length(name) BETWEEN 2 AND 24),
    attributes jsonb NOT NULL CHECK (jsonb_typeof(attributes)='object'),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(id,realm_id)
);
CREATE TABLE horses (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    knight_id bigint NOT NULL REFERENCES knights(id),
    name text NOT NULL,
    breed text NOT NULL,
    details jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(details)='object'),
    UNIQUE(id,knight_id)
);
CREATE TABLE knight_progression (
    knight_id bigint PRIMARY KEY REFERENCES knights(id),
    gold bigint NOT NULL DEFAULT 0 CHECK (gold>=0),
    xp bigint NOT NULL DEFAULT 0 CHECK (xp>=0),
    details jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(details)='object')
);
CREATE TABLE inventory (
    knight_id bigint NOT NULL REFERENCES knights(id),
    item_key text NOT NULL,
    quantity integer NOT NULL CHECK (quantity>0),
    PRIMARY KEY(knight_id,item_key)
);
CREATE TABLE knight_loadouts (
    knight_id bigint PRIMARY KEY REFERENCES knights(id),
    horse_id bigint,
    equipment jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(equipment)='object'),
    FOREIGN KEY(horse_id,knight_id) REFERENCES horses(id,knight_id)
);
CREATE TABLE injuries (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    knight_id bigint NOT NULL REFERENCES knights(id),
    injury_key text NOT NULL,
    inflicted_at timestamptz NOT NULL DEFAULT now(),
    recovers_at timestamptz NOT NULL,
    details jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(details)='object'),
    CHECK (recovers_at >= inflicted_at)
);
CREATE TABLE cooldowns (
    knight_id bigint NOT NULL REFERENCES knights(id),
    action_key text NOT NULL,
    available_at timestamptz NOT NULL,
    PRIMARY KEY(knight_id,action_key)
);
CREATE TABLE challenges (
    id uuid PRIMARY KEY,
    realm_id bigint NOT NULL REFERENCES realms(id),
    challenger_id bigint NOT NULL,
    opponent_id bigint NOT NULL,
    status text NOT NULL CHECK (status IN ('pending','accepted','declined','expired','cancelled','resolved')),
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL,
    details jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(details)='object'),
    FOREIGN KEY(challenger_id,realm_id) REFERENCES knights(id,realm_id),
    FOREIGN KEY(opponent_id,realm_id) REFERENCES knights(id,realm_id),
    CHECK (challenger_id<>opponent_id AND expires_at>created_at)
);
CREATE TABLE matches (
    id uuid PRIMARY KEY,
    realm_id bigint NOT NULL REFERENCES realms(id),
    challenge_id uuid UNIQUE REFERENCES challenges(id),
    mode text NOT NULL CHECK (mode IN ('training','competitive','tournament')),
    seed bigint NOT NULL,
    arena_key text NOT NULL,
    engine_version text NOT NULL,
    result jsonb NOT NULL CHECK (jsonb_typeof(result)='object'),
    completed_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(id,realm_id)
);
CREATE TABLE match_participants (
    match_id uuid NOT NULL,
    realm_id bigint NOT NULL,
    knight_id bigint NOT NULL,
    seat text NOT NULL CHECK (seat IN ('a','b')),
    PRIMARY KEY(match_id,seat),
    UNIQUE(match_id,knight_id),
    FOREIGN KEY(match_id,realm_id) REFERENCES matches(id,realm_id),
    FOREIGN KEY(knight_id,realm_id) REFERENCES knights(id,realm_id)
);
CREATE INDEX match_participants_knight ON match_participants(knight_id);
CREATE TABLE match_rewards (
    match_id uuid NOT NULL,
    knight_id bigint NOT NULL,
    gold_delta bigint NOT NULL CHECK (gold_delta>=0),
    xp_delta bigint NOT NULL CHECK (xp_delta>=0),
    PRIMARY KEY(match_id,knight_id),
    FOREIGN KEY(match_id,knight_id) REFERENCES match_participants(match_id,knight_id)
);
CREATE TABLE tournaments (
    id uuid PRIMARY KEY,
    realm_id bigint NOT NULL REFERENCES realms(id),
    name text NOT NULL,
    status text NOT NULL CHECK (status IN ('registration','active','completed','cancelled')),
    details jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(details)='object'),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(id,realm_id)
);
CREATE TABLE tournament_entries (
    tournament_id uuid NOT NULL,
    realm_id bigint NOT NULL,
    knight_id bigint NOT NULL,
    details jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(details)='object'),
    PRIMARY KEY(tournament_id,knight_id),
    FOREIGN KEY(tournament_id,realm_id) REFERENCES tournaments(id,realm_id),
    FOREIGN KEY(knight_id,realm_id) REFERENCES knights(id,realm_id)
);
CREATE TABLE houses (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    realm_id bigint NOT NULL REFERENCES realms(id),
    name text NOT NULL,
    details jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(details)='object'),
    UNIQUE(realm_id,name),
    UNIQUE(id,realm_id)
);
CREATE TABLE house_members (
    knight_id bigint PRIMARY KEY,
    realm_id bigint NOT NULL,
    house_id bigint NOT NULL,
    joined_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY(knight_id,realm_id) REFERENCES knights(id,realm_id),
    FOREIGN KEY(house_id,realm_id) REFERENCES houses(id,realm_id)
);
CREATE TABLE achievements (
    knight_id bigint NOT NULL REFERENCES knights(id),
    achievement_key text NOT NULL,
    awarded_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY(knight_id,achievement_key)
);
CREATE TABLE admin_audit (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    actor_id bigint REFERENCES accounts(id),
    action text NOT NULL,
    subject_id bigint REFERENCES accounts(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    details jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(details)='object')
);
