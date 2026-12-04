-- Settings changed on a remote that should survive a restart (a deploy), such as the sound switch (decision record
-- 0003 point 8). One row per setting; a setting with no row has its default.
CREATE TABLE settings (
    name TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
