Loads all allocation rows for this sale in one query. 
The double underscore path `sale_item__sale_id` walks from the allocation to its sale item to that item’s sale. 
`values_list` returns plain `(batch_id, quantity)` tuples instead of full objects, which is lighter, since only these two values are needed. 
This query uses the allocations, not the sale items, because only allocations record which batch each unit came from.