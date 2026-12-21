-- What was the age of each unsold parcel as known at a specific batch?
-- Report time is fixed at the simulation close, after all effective movements.
WITH chosen AS (
    SELECT item, MAX(version) AS version
    FROM revisions WHERE version <= :version GROUP BY item
)
SELECT s.item, s.site, s.units, s.path,
       :day - CAST(r.minute / 1440 AS INTEGER) AS receipt_age,
       :day - CAST(a.minute / 1440 AS INTEGER) AS site_age
FROM remaining s JOIN chosen USING (item, version)
JOIN movements r ON s.receipt = r.event
JOIN movements a ON s.arrival = a.event
ORDER BY s.item, s.site, r.minute, a.minute, s.path;
