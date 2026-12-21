# Inventory Age Audit

**Three units arrived at a store yesterday. They first entered the warehouse 111 days ago. Which date should trigger a review?**

This project tracks the original receipt of each remaining unit through transfers and sales. It also keeps the date it reached the current store. The two dates answer different questions. A planner looking for slow-moving stock across the network needs the first. A store manager checking shelf time needs the second.

[One-page case study](docs/Inventory_Age_Audit.pdf) · [Interactive report](docs/index.html) · [SQL checks](sql/reconcile.sql) · [Allocation engine](inventory/model.py)

Download the HTML and open it locally to try the controls. Everything runs offline. At **60 days**, switch between the two deliveries. The receipt-based count changes by 1,308 units even though store balances stay fixed.

## What the experiment found

| Age threshold at close | From first receipt | From store arrival | Units missed using store arrival |
| --- | ---: | ---: | ---: |
| 30 days | 472,045 | 261,006 | 211,039 |
| 60 days | 369,267 | 84,719 | 284,548 |
| 90 days | 189,399 | 8,709 | 180,690 |

Both rules evaluate the same 476,021 unsold units in stores. At 60 days, a report based on store arrival misses 77.1% of the units eligible by original receipt. The difference is specific to this synthetic scenario, which builds up unsold stock by design. The study makes no claim about realized savings or a real retailer.

## What happened when data arrived late

1. The first delivery contained 99,975 unique movements and 2,000 duplicate records in shuffled order.
2. A second delivery supplied 25 missing warehouse receipts. The ledger replayed all transfers and sales for only the 25 affected products out of 500. The original close remained queryable.
3. The revised projection matched a complete rebuild on all 31,217 remaining parcels and 64,431 sale allocations. Repeating the delivery created zero events and no new version.
4. SQL found no imbalances across 1,500 product-location pairs, 20,000 original receipts and 40,000 sales. A separate test followed individual units to verify the FIFO assignments. Balanced totals alone cannot establish the correct age.

## Reproduce it

Use Python 3.12 from the repository root. The runtime and tests use only the standard library, including SQLite.

~~~sh
python -m inventory demo
python -m unittest discover -s tests -v
~~~

Open the generated `build/index.html` or inspect `build/audit.json`. The checked-in [results](results/audit.json) are generated from seed 314159. All 20 tests can run without network access. To retain the ledger for inspection, pass a fresh SQLite filename to the demo.

~~~sh
python -m inventory demo --db study.sqlite
~~~

### Try the five-row example

~~~sh
python -m inventory ingest examples/initial.csv --db sample.sqlite
python -m inventory ingest examples/late.csv --db sample.sqlite
python -m inventory ingest examples/late.csv --db sample.sqlite
~~~

The first file includes a duplicate transfer. The late file inserts an earlier receipt. The last command reports zero inserted events and zero recalculated products. If the SQLite shell is installed, inspect the two versions with `sqlite3 sample.sqlite ".read sql/inspect.sql"`. The same SQL also works in a SQLite editor.

| Version | Units left in store | Original receipts behind those units |
| --- | ---: | --- |
| First close | 3 | All three from receipt `r` |
| After correction | 3 | One from `old`, two from `r` |

## Review the engineering

- [Design and limits](docs/design.md) — data contract, FIFO policy, transaction boundary, recovery and scaling.
- [Database schema](sql/schema.sql) and [as-of query](sql/age.sql) — append-only movements and versioned allocations.
- [Failure cases](tests/test_ledger.py) — duplicate delivery, insufficient stock, changed IDs, partial writes, retries and conflicting timestamps.
- [Independent unit-level check](tests/test_study.py) — full experimental history, separate representation and allocation algorithm.
- [Simulation](inventory/sample.py) — two distribution centers, twelve stores, 500 products, 160 days.

Luis Bernabel Lozano · [GitHub](https://github.com/Trigger00) · [LinkedIn](https://www.linkedin.com/in/luis-b-aba38357/)

Independent project built with AI assistance. All events are generated. No employer files, credentials or customer records are needed.
