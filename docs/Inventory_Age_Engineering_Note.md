# Reconstructing inventory age after a late receipt

Luis Bernabel Lozano  ·  Engineering note  ·  December 2026

A store received eight units and sold five. At close, the ledger traced the three remaining units to a single warehouse receipt. Then an older receipt arrived in the data feed. The store still held three units, but one of them had been in the network a day longer than the report showed.

## Replaying a transfer for product T01

The warehouse received two batches of T01. Call the earlier receipt A and the later one B. The first file records ten units from B, an eight-unit transfer and the sale of five. The transfer appears twice under the same event ID, so the ledger counts it once.

The second file records six units from A. The timestamp places A a day before B, although the ledger learned about it last. Sorting by the time each movement took place puts A at the front of the warehouse queue.

| Store allocation | 5 sold | 3 left |
| :--- |  ---: | ---: |
| First close | 5 from B | 3 from B |
| After FIFO replay | 5 from A | 1 from A, 2 from B |

*Allocation by receipt.* The letters identify the two warehouse receipts. Under first-in, first-out (FIFO), the first five of the eight transferred units leave the store first.

Replaying the transfer sends all six units from A and two from B. After the sale, the store holds one unit from A and two from B. All three units arrived at the store together. Their time on the shelf is identical, even though their time in the network differs.

## Why quantity checks accept both allocations

Consider a shortcut. Credit the six late units to the warehouse and leave every prior allocation in place. The warehouse now holds six units from A and two from B. A FIFO replay leaves eight units from B there. Both methods report eight in the warehouse, three in the store and five sold.

Even a check by receipt passes. Under the shortcut, all six units from A sit in the warehouse. Under FIFO, five were sold and one remains in the store. Both accounts explain all six units. Their transfer and sale histories tell them apart.

The ledger therefore tracks two dates for each remaining parcel. The original receipt determines network age. The most recent arrival determines time at the current store.

**Source files.** The example uses [the initial batch](https://github.com/Trigger00/inventory-age-audit/blob/47a87bb8b7be9213b7ff62e410f8c812752c0ccf/examples/initial.csv) and [the late receipt](https://github.com/Trigger00/inventory-age-audit/blob/47a87bb8b7be9213b7ff62e410f8c812752c0ccf/examples/late.csv). The event IDs are `r` for B, `old` for A, `t` for the transfer and `s` for the sale.

## Testing the shortcut across 500 products

The simulation covers 100,000 movements at two warehouses and twelve stores. The first batch includes 2,000 duplicates and omits 25 receipts, one per affected product. The second batch supplies those receipts. Both runs end with the same movement records.

The control run deliberately keeps all prior allocations and credits the late stock to the warehouses. The other replays every movement of the affected products across all sites in event-time order. Each site issues its earliest local arrivals first. A transfer preserves the original receipt date.

Both runs pass all 61,500 SQL checks covering 1,500 product and location pairs, 20,000 receipts and 40,000 sales. Both leave 476,021 units in stores at the June 30, 2025 close. Their age reports differ.

**Table 1.** Store units at least as old as each threshold, measured from first receipt. The last column shows the change after replay.

| Minimum age | Shortcut | FIFO replay | Change |
| :--- |  ---: | ---: | ---: |
| 30 days | 471,490 | 472,045 | +555 |
| 60 days | 367,959 | 369,267 | +1,308 |
| 90 days | 189,399 | 189,399 | 0 |

At 90 days the two reports agree. A test at that cutoff alone would miss the problem. At 60 days, the shortcut leaves 1,308 units off the review list.

Grouping by product, store and original receipt reveals a larger difference. Summing only the positive changes avoids counting each reassignment twice and gives 2,240 units. At least that many units must change receipt assignment to reconcile the reports. Some stay on the same side of the 60-day cutoff.

## Checking the allocation independently

The replay matches a full rebuild on 31,217 remaining parcels and 64,431 sale allocations. A separate test tracks each unit individually to check the FIFO rule itself. Repeating the late batch creates no new version, and the original close remains available for audit.

Each product has its own stock, so the replay rebuilds only the 25 affected histories. SQL still scans the full ledger. Runtime was never measured. The model assumes immediate transfers, whole units and no returns.

### Reproduction and scope

[Inventory Age Audit](https://github.com/Trigger00/inventory-age-audit/tree/47a87bb8b7be9213b7ff62e410f8c812752c0ccf) at `47a87bb` · Python 3.12 · SQLite · seed 314159. See the [allocator](https://github.com/Trigger00/inventory-age-audit/blob/47a87bb8b7be9213b7ff62e410f8c812752c0ccf/inventory/model.py), [SQL checks](https://github.com/Trigger00/inventory-age-audit/blob/47a87bb8b7be9213b7ff62e410f8c812752c0ccf/sql/reconcile.sql) and [unit-level test](https://github.com/Trigger00/inventory-age-audit/blob/47a87bb8b7be9213b7ff62e410f8c812752c0ccf/tests/test_study.py).

The companion script [`analysis/late_receipt_check.py`](../analysis/late_receipt_check.py) adds the deliberately flawed control in memory. The published project uses replay. The data are synthetic. AI assisted with the analysis and writing.
