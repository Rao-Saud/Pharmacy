```python
plan = []
```
Creates the empty list that will hold one entry per requested medicine. It is the function’s final output. Nothing in it touches the database.

```python
for medicine_id, quantity in cleaned_items:
```
Loops over the validated `(medicine_id, quantity)` pairs. Each pair is unpacked into two variables in one step. The list is already sorted by medicine id, so lines are processed in a stable order.

```python
medicine = medicines[medicine_id]
```
Looks up the `Medicine` object in the dictionary that `in_bulk` built earlier. This is a plain in-memory lookup, not a query. It cannot fail with a missing key, because the “unknown medicine” check at the top of the function already guaranteed every id is present.
```python
if medicine.selling_price is None:
    raise SaleError(f"{medicine.name} has no selling price set.")
```
A guard against a medicine that was created without a price. If the price were `null`, the later multiplication of price by quantity would crash with a confusing `TypeError`, or worse, produce a bad total. Raising a `SaleError` instead gives the cashier a clear message naming the medicine. The f before the string lets `{medicine.name}` be filled in with the actual name. Note that this guard only matters if your price field allows null. If it doesn’t, the check is harmless but unnecessary.

```python
remaining = quantity
```
A countdown counter. It starts at the full requested amount and shrinks as batches supply units. When it reaches zero, the line is fully covered. The original quantity is kept untouched because the plan needs it later.

```python
takes = []
```

An empty list for this line’s allocations. Each entry will be a `(batch, amount)` pair, saying “take this many units from this batch.”

```python
for batch in by_medicine[medicine_id]:
```
Walks this medicine’s sellable batches. Because of the query’s ordering, they arrive earliest-expiry first, so the loop visits the soonest-to-expire batch first. That ordering is what makes this FEFO. If the medicine had no sellable batches, `defaultdict` returns an empty list and the loop body never runs, though Pass 1 would have rejected that case already.
```python
if remaining == 0:
    break
```
Exit condition. Once the line is fully covered, stop looking at further batches. Without it, the loop would continue and compute `min(..., 0)`, producing zero-quantity takes. Those would be recorded as allocations and later violate your positive-quantity constraint. The check runs at the top of each iteration, so it also prevents an empty allocation when a previous batch exactly covered the request.

```python
take = min(batch.quantity_remaining, remaining)
```
The core decision. It takes whichever is smaller:

the batch’s entire stock, if the batch can’t cover everything still needed, or
just the amount still needed, if the batch has more than enough.

This guarantees the take never exceeds either what the batch holds or what the customer still needs.

```python
takes.append((batch, take))
```

Records the decision as a `(batch, amount)` pair. Only the plan is being built. The batch’s quantity_remaining is not changed here. The actual database decrement happens later in create_sale.

```python
remaining -= take
```
Reduces the countdown by what this batch supplied. If it reaches zero, the next loop iteration’s check ends the loop.

```python
plan.append({...})
```
After the inner loop, it adds one dictionary to the plan describing this line:

`"medicine": medicine` is the Medicine object, so `create_sale` can create the sale item without another lookup.
`"quantity": quantity` is the requested amount.
`"unit_price": _money(medicine.selling_price)` is the price read from the server’s own medicine record and rounded to two decimal places with the shared helper. The client never supplies it. The price is captured now, so the subtotal and the stored sale item use the same value.
`"takes": takes` is the list of (batch, amount) pairs.

```python
return plan
```
Returns the completed plan to `create_sale`, which uses it to compute totals and perform all the writes.

### Worked example

Request 15 units of a medicine whose sellable batches are A1 (10 units, expires soonest) and A2 (20 units).

`remaining = 15, takes = []`.
`Batch A1`: remaining isn’t 0, `take = min(10, 15) = 10`, `takes = [(A1, 10)]`, `remaining = 5`.
`Batch A2`: remaining isn’t 0, `take = min(20, 5) = 5`, `takes = [(A1, 10), (A2, 5)]`, `remaining = 0`.
The loop ends. The plan entry holds both takes.

Things worth knowing

- No leftover check after the loop. The code assumes remaining is zero when the inner loop finishes, because Pass 1 verified the stock. If you want extra safety against a future bug, add a check after the loop that raises an error if remaining isn’t zero.
- The batch objects are never modified here. Their in-memory quantities stay at the values read when they were locked.
- No database queries run in this block. Everything it uses was loaded earlier, which is why the whole function costs only a fixed number of queries regardless of cart size.