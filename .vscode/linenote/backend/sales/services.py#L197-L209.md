```python
allocations = []
```
An empty list that collects this line’s allocation records, so they can be inserted together afterward.

### The inner loop

```python
for batch, take in entry["takes"]:
```
Visits each `(batch, amount)` pair the plan decided on, in FEFO order.

### The guarded stock decrement

```python
updated = Batch.objects.filter(
    pk=batch.pk, quantity_remaining__gte=take
).update(quantity_remaining=F("quantity_remaining") - take)
```
This is the most important line for stock safety.

- `filter(pk=batch.pk, quantity_remaining__gte=take)` targets this one batch, but only if it still holds at least take units.
- `.update(...)` runs a single SQL UPDATE.
- `F("quantity_remaining") - take` tells the database to subtract from its own current value, rather than Python reading a number and writing back a stale one. Two requests can never overwrite each other’s changes this way.
- `updated` receives the number of rows changed, which is 1 on success and 0 if the condition failed.

### The safety check

```python
if updated != 1:
    raise SaleError(f"Stock changed for batch {batch.batch_number}. Please retry.")
```
If zero rows were updated, the stock was not what the plan expected, which should not happen because the batches are locked. It is a last line of defense. Raising the error rolls back the entire sale, so stock can never go negative. The message tells the cashier to retry.

### Collecting the allocation

```python
allocations.append(SaleItemAllocation(sale_item=item, batch=batch, quantity=take))
```
Builds an allocation record linking this sale line to this batch with the amount taken. It is only created in memory so far. These records are what let a void return stock to exactly the right batches.

```python
SaleItemAllocation.objects.bulk_create(allocations)
```
After the inner loop, it inserts all of this line’s allocation rows in a single query. Bulk creation is safe here because allocations have no custom save logic, unlike sale items.