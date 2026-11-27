### Line 3: `sale.invoice_number = number`

- `update()` changes the database row but does not change the Python object you are holding. Without this line, `sale.invoice_number` would still be `None` in memory, even though the database has the number.
- Setting it on the object means the serializer can read sale.invoice_number straight away when building the API response, with no need to fetch the sale again from the database.
- This is a purely in-memory assignment. It does not write anything. The database write was already done on the previous line.
Skipping this line is a classic subtle bug: the sale is saved correctly, but the API response shows "invoice_number": null, and it looks like numbering is broken when it isn’t.

### Line 4: `return number`

- The function hands the string back to the caller. In `create_sale` you ignore the return value, since the number is already on the sale object, but returning it is useful for shell testing and for any future caller that wants it directly.
- It also makes the function easy to test, because you can compare the returned value against what you expect.