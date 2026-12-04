-- Any kind of game (game_kinds.py): the kinds of game and the names and points of their balls were listed here
-- too (0001, 0002), so a new kind of game needed a migration as well. They are checked by the app against
-- game_kinds.py now; the database keeps any kind and ball name, and points of 0 or more. Every other rule stays.
--
-- SQLite can't change a table's CHECK rules, so games and taps are made again with the same columns and rows,
-- and shots with them (it refers to games). The new tables are filled first and the old ones dropped children
-- first, so no foreign key ever points nowhere; renaming a table updates the references to it.

CREATE TABLE games_new (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind <> ''),
    player1_id INTEGER NOT NULL REFERENCES players (id),
    player2_id INTEGER NOT NULL REFERENCES players (id),
    breaker_id INTEGER NOT NULL REFERENCES players (id),
    started_at REAL NOT NULL,
    ended_at REAL,
    winner_id INTEGER REFERENCES players (id),
    CHECK (player1_id <> player2_id),
    CHECK (breaker_id IN (player1_id, player2_id)),
    CHECK (winner_id IS NULL OR winner_id IN (player1_id, player2_id))
);
INSERT INTO games_new SELECT id, kind, player1_id, player2_id, breaker_id, started_at, ended_at, winner_id FROM games;

CREATE TABLE taps_new (
    id INTEGER PRIMARY KEY,
    game_id INTEGER NOT NULL REFERENCES games_new (id),
    action TEXT NOT NULL CHECK (action IN ('pot', 'foul', 'swap')),
    player_id INTEGER NOT NULL REFERENCES players (id),
    points INTEGER NOT NULL DEFAULT 0 CHECK (points >= 0),
    ball TEXT CHECK (ball IS NULL OR ball <> ''),
    foul_kind TEXT CHECK (
        foul_kind IS NULL OR foul_kind IN ('cue_ball', 'no_rail', 'wrong_ball', 'double_hit', 'other')
    ),
    made_at REAL NOT NULL,
    undone_at REAL,
    CHECK (foul_kind IS NULL OR action = 'foul')
);
INSERT INTO taps_new SELECT id, game_id, action, player_id, points, ball, foul_kind, made_at, undone_at FROM taps;

CREATE TABLE shots_new (
    id INTEGER PRIMARY KEY,
    game_id INTEGER NOT NULL REFERENCES games_new (id),
    started_at REAL NOT NULL,
    ended_at REAL NOT NULL,
    CHECK (ended_at >= started_at)
);
INSERT INTO shots_new SELECT id, game_id, started_at, ended_at FROM shots;

DROP TABLE shots;
DROP TABLE taps;
DROP TABLE games;
ALTER TABLE games_new RENAME TO games;
ALTER TABLE taps_new RENAME TO taps;
ALTER TABLE shots_new RENAME TO shots;

CREATE INDEX games_ended_at ON games (ended_at);
CREATE INDEX taps_game ON taps (game_id);
CREATE INDEX shots_game ON shots (game_id);
