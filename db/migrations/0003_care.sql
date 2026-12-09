CREATE TABLE horse_grooming (
    horse_id bigint NOT NULL REFERENCES horses(id),
    day date NOT NULL,
    groomed_at timestamptz NOT NULL,
    PRIMARY KEY(horse_id,day),
    CHECK (day = (groomed_at AT TIME ZONE 'UTC')::date)
);
CREATE TABLE drill_attempts (
    knight_id bigint NOT NULL REFERENCES knights(id),
    day date NOT NULL,
    drill_key text NOT NULL CHECK (drill_key IN ('accuracy','seat','defence','horsemanship')),
    attempted_at timestamptz NOT NULL,
    roll integer NOT NULL CHECK (roll BETWEEN 1 AND 20),
    bonus integer NOT NULL CHECK (bonus BETWEEN 2 AND 18),
    target integer NOT NULL CHECK (target IN (19,20)),
    success boolean NOT NULL CHECK (success = (roll+bonus>=target)),
    PRIMARY KEY(knight_id,day,drill_key),
    CHECK (day = (attempted_at AT TIME ZONE 'UTC')::date)
);
ALTER TABLE injuries ADD UNIQUE(id,knight_id);
CREATE TABLE injury_treatments (
    id uuid PRIMARY KEY,
    knight_id bigint NOT NULL REFERENCES knights(id),
    injury_id bigint NOT NULL,
    provider text NOT NULL CHECK (provider IN ('faith_healer','shady_doctor','private_doctor')),
    treated_at timestamptz NOT NULL,
    cost integer NOT NULL CHECK (cost > 0),
    success boolean NOT NULL,
    hours_reduced double precision NOT NULL CHECK (hours_reduced >= 0 AND hours_reduced <= 30),
    support_ready boolean NOT NULL CHECK (NOT support_ready OR success),
    consumed_match uuid REFERENCES matches(id),
    outcome jsonb NOT NULL CHECK (jsonb_typeof(outcome)='object'),
    FOREIGN KEY(injury_id,knight_id) REFERENCES injuries(id,knight_id),
    CHECK (success OR hours_reduced=0)
);
CREATE INDEX injury_treatments_support ON injury_treatments(knight_id,treated_at DESC)
    WHERE support_ready AND consumed_match IS NULL;
