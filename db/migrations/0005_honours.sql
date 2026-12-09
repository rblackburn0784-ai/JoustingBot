CREATE TABLE equipped_titles (
    knight_id bigint PRIMARY KEY REFERENCES knights(id),
    title_key text NOT NULL CHECK (length(title_key) BETWEEN 1 AND 64),
    equipped_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE daily_claims (
    knight_id bigint NOT NULL REFERENCES knights(id),
    day date NOT NULL,
    goal_key text NOT NULL CHECK (goal_key IN ('training','challenge','arena')),
    renown integer NOT NULL,
    claimed_at timestamptz NOT NULL,
    PRIMARY KEY(knight_id,day,goal_key),
    CHECK (day=(claimed_at AT TIME ZONE 'UTC')::date),
    CHECK (renown=CASE goal_key WHEN 'training' THEN 3 WHEN 'challenge' THEN 5 WHEN 'arena' THEN 8 END)
);
CREATE TABLE loadout_presets (
    knight_id bigint NOT NULL REFERENCES knights(id),
    name text NOT NULL CHECK (name IN ('balanced','defence','speed')),
    horse_id bigint NOT NULL,
    gear jsonb NOT NULL CHECK (jsonb_typeof(gear)='object'),
    tactics jsonb NOT NULL CHECK (jsonb_typeof(tactics)='object'),
    PRIMARY KEY(knight_id,name),
    FOREIGN KEY(horse_id,knight_id) REFERENCES horses(id,knight_id)
);
