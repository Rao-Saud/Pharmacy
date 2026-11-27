### The subtotal

```python
subtotal = sum(
    (entry["unit_price"] * entry["quantity"] for entry in plan),
    Decimal("0.00"),
)
```
- For each plan entry, it multiplies the unit price by the quantity, giving the line total.
- `sum` adds them all together.
- The second argument, `Decimal("0.00")`, is the starting value. Without it, sum starts from the integer 0. That still works with decimals, but it can produce a plain 0 for an empty plan instead of a properly formatted decimal. Starting from a decimal keeps the type consistent.
- The prices are decimals throughout, so there are no floating-point errors.

```python
subtotal = _money(subtotal)
```
Rounds to exactly two decimal places using the shared helper. The unit prices were already rounded, so this is a safety net that keeps the stored value in exactly the format your constraints and decimal fields expect.

### The discount check

```python
if discount > subtotal:
    raise SaleError("Discount cannot exceed the subtotal.")
```
Rejects a discount larger than the sale. This must happen after the subtotal is known, which is why it isn’t in the earlier validation. It matches your Step 2 check constraint, so the service rejects it politely before the database would have to.

```python
total = subtotal - discount
```
The amount the customer pays. Because the discount can’t exceed the subtotal, the total is never negative. This also satisfies your constraint that total equals subtotal minus discount.