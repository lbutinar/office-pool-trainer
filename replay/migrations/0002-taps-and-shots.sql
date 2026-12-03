-- The score (decision records 0002 point 5 and 0003 point 6): every tap on a remote during a game, and every shot
-- the app detected. The score, the fouls and whose turn it is are worked out from these (score.py), never stored.
-- Times are Unix seconds.

-- A tap: a ball potted, a foul, or the turn handed over by hand. Undo marks a tap undone_at and keeps it.
-- points: for a pot, the ball's value (1 in pool); for a foul, the penalty the opponent gets (snooker; 0 in pool).
-- player_id: who potted or fouled; for a swap, who the table was handed to.
CREATE TABLE taps (
    id INTEGER PRIMARY KEY,
    game_id INTEGER NOT NULL REFERENCES games (id),
    action TEXT NOT NULL CHECK (action IN ('pot', 'foul', 'swap')),
    player_id INTEGER NOT NULL REFERENCES players (id),
    points INTEGER NOT NULL DEFAULT 0 CHECK (points BETWEEN 0 AND 7),
    ball TEXT CHECK (ball IS NULL OR ball IN ('red', 'yellow', 'green', 'brown', 'blue', 'pink', 'black')),
    foul_kind TEXT CHECK (
        foul_kind IS NULL OR foul_kind IN ('cue_ball', 'no_rail', 'wrong_ball', 'double_hit', 'other')
    ),
    made_at REAL NOT NULL,
    undone_at REAL,
    CHECK (foul_kind IS NULL OR action = 'foul')
);

CREATE INDEX taps_game ON taps (game_id);

-- A shot: from the first ball moving to the last one stopping. Who played it follows from the taps.
CREATE TABLE shots (
    id INTEGER PRIMARY KEY,
    game_id INTEGER NOT NULL REFERENCES games (id),
    started_at REAL NOT NULL,
    ended_at REAL NOT NULL,
    CHECK (ended_at >= started_at)
);

CREATE INDEX shots_game ON shots (game_id);
