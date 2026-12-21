-- Follow the original receipt behind each parcel, including old revisions.
SELECT s.version, s.item, s.site, s.receipt, s.arrival, s.units,
       CAST(a.minute / 1440 AS INTEGER) - CAST(r.minute / 1440 AS INTEGER) AS days_before_arrival,
       s.path
FROM remaining s
JOIN movements r ON s.receipt = r.event
JOIN movements a ON s.arrival = a.event
WHERE s.item = 'T01' AND s.site = 'Store'
ORDER BY s.version, r.minute, a.minute;
