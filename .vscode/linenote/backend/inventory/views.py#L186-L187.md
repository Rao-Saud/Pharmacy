These two lines build the response for the cancel action.

## Line 1: `purchase = self.get_queryset().get(pk=purchase.pk)`

This re-fetches the purchase from the database, using the viewset’s `get_queryset()`, which includes the `select_related` and `prefetch_related` calls.

It’s needed because `cancel_purchase` returns its own copy of the purchase, loaded inside the service with only a row lock and none of those preloads. If you serialized that copy directly, the serializer would run extra queries as it read the supplier, the user, the items, and each item’s medicine. Re-fetching through `get_queryset()` loads all of that up front in a few queries, so the serializer reads from memory.

It also gives you a fresh copy that reflects what was actually saved (the cancelled status), rather than an object that went through the service.

## Line 2: `return Response(self.get_serializer(purchase).data)`

`self.get_serializer(purchase)` builds a `PurchaseSerializer` for that purchase. Using `get_serializer` instead of calling the class directly means the request is passed along in the serializer’s context, which is the standard DRF approach.
`.data` turns the purchase into a plain dictionary: supplier name, status, items with line totals and batch IDs, and so on.
`Response(...)` sends it back as JSON with the default 200 status.

The client receives the full updated purchase, showing the new “cancelled” status, so the frontend doesn’t need a second request to refresh.

**Is it required?**

No. Without line 1, the response would still be correct, just slower, because of the extra queries. For a single purchase with a handful of items, the difference is small, so removing line 1 and serializing the returned purchase directly would also work.