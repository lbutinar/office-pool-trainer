-- Players, games and the command ids that make remote taps safe to retry (decision record 0002, points 4 and 5).
-- Times are Unix seconds. A game with ended_at NULL is being played; one that ended with winner_id NULL was
-- ended with no result and counts for nothing.

CREATE TABLE players (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    created_at REAL NOT NULL
);

CREATE TABLE games (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('8-ball', '9-ball', 'snooker')),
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

CREATE INDEX games_ended_at ON games (ended_at);

-- One row per command a remote sent, saved in the same transaction as the change it made, so a retried command
-- (same id) changes nothing and gets the same answer.
CREATE TABLE commands (
    id TEXT PRIMARY KEY,
    action TEXT NOT NULL,
    answer TEXT NOT NULL,
    received_at REAL NOT NULL
);
