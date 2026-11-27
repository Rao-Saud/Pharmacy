### What problem it solves

The earlier query returns one flat list of batches covering every medicine in the cart, for example: `A1, A2, B1, C1, C2`. Later code needs to ask, “which batches belong to medicine B?” Searching the whole flat list for every cart line would be slow and clumsy. This snippet reorganizes the flat list into a lookup table once, so each later question is a single dictionary lookup.

### What it builds

A dictionary where each key is a medicine id and each value is the list of that medicine’s batches. For the example above:

- `7` maps to `[A1, A2]`
- `9` maps to `[B1]`
- `12` maps to `[C1, C2]`

## Line 1: `by_medicine = defaultdict(list)`

- A normal dictionary raises a `KeyError` if you read a key that doesn’t exist yet. A `defaultdict` instead creates a default value on first access.
- `list` is the factory: the first time a new key is touched, `defaultdict` automatically creates an empty list for it.

This gives you two benefits:
- While building: you don’t need an “if the key isn’t there yet, create the list” check before each append.
- While reading later: asking for a medicine with no sellable batches returns an empty list rather than crashing. `sum([])` is `0`, so the availability check correctly reports zero stock and produces a clean “insufficient stock” message instead of an error.

## Line 2: `for batch in batches`:

This iterates over the queryset. Because the queryset is lazy, the database query, and the row locks from `select_for_update()`, actually happen here, on the first iteration.
That is why this must run inside the `transaction.atomic()` block, which `create_sale` provides.
The queryset is fetched once and fully loaded. Nothing re-queries the database on later passes over the same data.

## Line 3: `by_medicine[batch.medicine_id].append(batch)`

`batch.medicine_id` is the raw foreign key value stored on the batch. Using `medicine_id` rather than `batch.medicine.id` matters: the former is already in memory, while the latter would trigger an extra database query for every batch.
The batch is appended to the list for its medicine.

### Why the order inside each list is already correct

The query used `order_by("medicine_id", "expiry_date", "id")`. Rows arrive sorted by medicine first, then by earliest expiry. Since the loop processes them in that order and appends one at a time, each medicine’s list ends up in earliest-expiry-first order. No extra sorting is needed. This is what makes the later allocation loop a correct FEFO implementation: walking the list from the front means taking from the soonest-to-expire batch first. If you ever changed the query’s ordering, this grouping would silently change the allocation behavior.

### How it’s used afterwards

- Availability check: `sum(b.quantity_remaining for b in by_medicine[medicine_id])` gives the total sellable stock for one medicine.
- Allocation: `for batch in by_medicine[medicine_id]` walks that medicine’s batches in FEFO order.

Both rely on this grouped structure, which is why the data is organized once up front.

### What it does not do

It does not filter, lock, or modify anything. Filtering and locking were done by the query. This is purely an in-memory reorganization of rows that were already fetched.