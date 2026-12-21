PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS batches (
    version INTEGER PRIMARY KEY,
    inserted INTEGER NOT NULL,
    duplicates INTEGER NOT NULL,
    items INTEGER NOT NULL
);

-- A null source is a first receipt. A null destination is a final sale.
CREATE TABLE IF NOT EXISTS movements (
    event TEXT PRIMARY KEY NOT NULL,
    item TEXT NOT NULL,
    minute INTEGER NOT NULL CHECK (minute >= 0),
    src TEXT,
    dst TEXT,
    units INTEGER NOT NULL CHECK (units > 0),
    batch INTEGER NOT NULL REFERENCES batches(version),
    UNIQUE (item, minute),
    CHECK (src IS NOT dst)
);

-- A revision with no remaining stock must still supersede the previous one.
CREATE TABLE IF NOT EXISTS revisions (
    item TEXT NOT NULL,
    version INTEGER NOT NULL REFERENCES batches(version),
    PRIMARY KEY (item, version)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS remaining (
    item TEXT NOT NULL,
    version INTEGER NOT NULL,
    site TEXT NOT NULL,
    receipt TEXT NOT NULL REFERENCES movements(event),
    arrival TEXT NOT NULL REFERENCES movements(event),
    units INTEGER NOT NULL CHECK (units > 0),
    path TEXT NOT NULL,
    FOREIGN KEY (item, version) REFERENCES revisions(item, version)
);
CREATE INDEX IF NOT EXISTS stock_by_version ON remaining(item, version);

CREATE TABLE IF NOT EXISTS consumed (
    item TEXT NOT NULL,
    version INTEGER NOT NULL,
    receipt TEXT NOT NULL REFERENCES movements(event),
    sale TEXT NOT NULL REFERENCES movements(event),
    units INTEGER NOT NULL CHECK (units > 0),
    FOREIGN KEY (item, version) REFERENCES revisions(item, version)
);
CREATE INDEX IF NOT EXISTS sold_by_version ON consumed(item, version);

CREATE VIEW IF NOT EXISTS latest AS
    SELECT item, MAX(version) AS version FROM revisions GROUP BY item;

CREATE VIEW IF NOT EXISTS stock AS
    SELECT r.* FROM remaining r JOIN latest USING (item, version);

CREATE VIEW IF NOT EXISTS sold AS
    SELECT c.* FROM consumed c JOIN latest USING (item, version);
