# From a delivery to a reproducible close

The application processes stock movements for one closing date. Two clocks matter. The effective minute determines the order in which stock moved. The committed batch determines what information was available when a report was produced. A receipt can be new information about an old movement.

## Input contract

The command accepts UTF-8 CSV with this exact header. Empty endpoints have a specific meaning.

~~~csv
event,item,minute,src,dst,units
r,T01,1440,,Warehouse,10
t,T01,8700,Warehouse,Store,8
s,T01,8800,Store,,5
~~~

| Field | Required meaning |
| --- | --- |
| event | Globally unique source ID. The same payload under the same ID can be retried. A changed payload under that ID rejects the batch. |
| item | Stable product ID. Each product owns its complete network of transfers. |
| minute | Nonnegative whole minute since a shared epoch. The example permits one event per item per minute. Ambiguous sequences fail closed. |
| src, dst | Empty source for an external receipt, empty destination for a sale. Otherwise the two locations must differ. |
| units | Positive whole units. No fractional units, returns, negative adjustments or cancellations. |

For the simulation, minute zero is midnight on January 22, 2025. The closing date is June 30, 2025. All supplied movements must be effective by the close. Age is a difference in calendar days. The query in `sql/age.sql` takes the closing day index and the maximum batch version the reader may see. It does not filter a later ledger back to a historical effective date.

## Why a product is the replay boundary

A late receipt can change which units a warehouse ships, which units a store forwards and which units the final store sells. Rebuilding only the receiving warehouse can silently preserve correct counts and incorrect ages. This implementation rereads each affected product in event-time order, across every site. No movement consumes units from a different product.

Each site holds a FIFO queue of parcels. A receipt starts a parcel with its own event ID. A transfer takes from the head of the source queue and appends the parcel to the destination queue, retaining the full receipt path. A partial transfer splits the head parcel. A sale attributes the sold quantity to its original receipt. A site issues units in local arrival order, even if a later arrival has an earlier network origin.

The original receipt answers how long stock has been in the network. The final arrival answers how long the store has held it. Neither measure determines the manufacturing or expiration date.

## Write path

1. Start a SQLite write transaction. Record only previously unseen events and collect their product IDs. Reject a conflicting ID, an ambiguous time or a negative intermediate balance. An all-duplicate delivery leaves no new batch.
2. Append a product revision and its remaining parcels and sale allocations. Store an explicit revision even for an empty ending balance so old stock cannot reappear.
3. Run the SQL checks over the proposed current state. Reconcile credits minus debits by site, receipts against unsold plus sold units, and recorded sales against the allocations they consumed.
4. Commit once. An interrupted write rolls back events, projections and the batch together. An earlier report can still select its original version. The tests also reopen a file-backed database and retry a completed batch.

The replay comparison verifies incremental publication. The unit-level specification in the test suite uses a list per site and one element per unit. It checks receipt assignment and every remaining path independently of the lot allocator. Both checks are necessary because an accounting identity cannot catch an incorrect FIFO order.

## Cost and next design decisions

The next delivery replays only the affected product histories. That reduces projection work in this scenario. The SQL reconciliation still scans the full ledger, and the experiment does not measure production throughput. Path copying grows with transfer depth. Histories and previous projections accumulate on disk.

The single SQLite writer is a deliberate choice for a reproducible local demonstration. A larger system would partition by product, use authoritative sequence numbers, and stage outputs behind a versioned manifest. A consistent release would make all validated partitions visible together. Time in transit, returns, policy exceptions and master data changes would require separate events and additional controls.

## Reproduce the late correction manually

The small example records a receipt of ten, a transfer of eight and a sale of five. The original store balance is three units. A previously missing receipt of six predates the original ten. Under FIFO, the transfer now contains six earlier units and two later units. Selling five consumes the earlier units first. Three units remain, with two different origin dates.
