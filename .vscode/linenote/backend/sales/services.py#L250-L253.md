```python
for batch_id in batch_ids:
```
Visits each batch in the same sorted order.

```python
updated = Batch.objects.filter(
    pk=batch_id
    ).update(
        quantity_remaining=F("quantity_remaining") + to_return[batch_id])
```
Returns the stock. `F("quantity_remaining") + amount` makes the database add to its own current value in one statement, so this is safe even if another sale changed the batch a moment ago. updated receives the number of rows changed.

```python
if updated != 1:
    raise SaleError("Could not return stock to a batch. Void cancelled.")
```
Safety net. Exactly one row should be updated. Anything else means something unexpected happened, so the error rolls back the whole void instead of leaving stock half returned.