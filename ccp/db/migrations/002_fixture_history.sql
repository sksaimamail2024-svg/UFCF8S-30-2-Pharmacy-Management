CREATE TABLE fixture_loads (
    name TEXT PRIMARY KEY CHECK (length(trim(name)) > 0),
    loaded_at TEXT NOT NULL CHECK (
        strftime('%Y-%m-%dT%H:%M:%S+00:00', loaded_at) IS NOT NULL
        AND strftime('%Y-%m-%dT%H:%M:%S+00:00', loaded_at) = loaded_at
    )
);

