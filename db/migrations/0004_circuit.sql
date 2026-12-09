CREATE UNIQUE INDEX tournaments_one_open ON tournaments(realm_id)
    WHERE status IN ('registration','active');
ALTER TABLE houses ADD COLUMN archived_at timestamptz;
ALTER TABLE houses DROP CONSTRAINT houses_realm_id_name_key;
CREATE UNIQUE INDEX houses_active_name ON houses(realm_id,lower(name)) WHERE archived_at IS NULL;
CREATE TABLE house_departures (
    knight_id bigint PRIMARY KEY,
    realm_id bigint NOT NULL,
    house_id bigint NOT NULL,
    departed_at timestamptz NOT NULL,
    FOREIGN KEY(knight_id,realm_id) REFERENCES knights(id,realm_id),
    FOREIGN KEY(house_id,realm_id) REFERENCES houses(id,realm_id)
);
CREATE TABLE tournament_bouts (
    id uuid PRIMARY KEY,
    tournament_id uuid NOT NULL,
    realm_id bigint NOT NULL,
    round_no integer NOT NULL CHECK (round_no>=0),
    bout_no integer NOT NULL CHECK (bout_no>=0),
    red_id bigint NOT NULL,
    blue_id bigint NOT NULL,
    winner_id bigint NOT NULL,
    match_id uuid NOT NULL UNIQUE,
    FOREIGN KEY(tournament_id,realm_id) REFERENCES tournaments(id,realm_id),
    FOREIGN KEY(red_id,realm_id) REFERENCES knights(id,realm_id),
    FOREIGN KEY(blue_id,realm_id) REFERENCES knights(id,realm_id),
    FOREIGN KEY(match_id,realm_id) REFERENCES matches(id,realm_id),
    UNIQUE(tournament_id,round_no,bout_no),
    CHECK (id=match_id AND red_id<>blue_id AND winner_id IN (red_id,blue_id))
);
