from django.db import connection, transaction
from django.db.models import F
from django.utils import timezone
from .models import Sale, PaymentMethod, SaleStatus, SaleItem, SaleItemAllocation
from inventory.models import Prescription, Medicine, Batch
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation

def build_invoice_number(sale_id, year):
    return f"INV-{year}-{sale_id:06d}"

def assign_invoice_number(sale, year):
    """
    Build the invoice number from the sale's primary key and store it.
    Must be called inside transaction.atomic() on a saved Sale.
    """
    if sale.pk is None:
        raise RuntimeError("Sale must be saved before assigning an invoice number.")
    if not connection.in_atomic_block:
        raise RuntimeError("assign_invoice_number must be called inside a transaction.atomic() block.")

    number = build_invoice_number(sale.pk, year)
    Sale.objects.filter(pk=sale.pk).update(invoice_number=number)
    sale.invoice_number = number
    return number

class SaleError(Exception):
    """Custom exception for sale-related errors."""

# Always round with one helper, so totals, line totals, and discounts never disagree.
def _money(value):
    """
    Convert a value to a Decimal with two decimal places, rounding half up.
    """
    return Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

def validate_sale_input(items, discount):
    if not items:
        raise SaleError("Sale must have at least one item.")

    seen = set()
    cleaned = []
    for position, raw in enumerate(items, start=1):
        medicine = raw.get("medicine")
        medicine_id = getattr(medicine, "pk", medicine)
        quantity = raw.get("quantity")

        if medicine_id is None:
            raise SaleError(f"Item {position}: Medicine is required.")
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
            raise SaleError(f"Item {position}: Quantity must be a positive whole number.")
        if medicine_id in seen:
            raise SaleError(f"The same medicine appears on more than one line.")
        
        seen.add(medicine_id)
        cleaned.append((medicine_id, quantity))

    cleaned.sort(key=lambda x: x[0])  # Sort by medicine_id for consistency

    try:
        discount = _money(discount or 0)
    except (InvalidOperation, ValueError, TypeError):
        raise SaleError("Invalid discount value.")
    if discount < 0:
        raise SaleError("Discount cannot be negative.")

    return cleaned, discount

# In the following function, the prescription is locked so two cashiers can’t dispense it at
# the same time. Locking it before the batches keeps the lock order consistent across the service.
def _resolve_prescription(prescription, patient):
    if prescription is None:
        return None, patient

    prescription_id = getattr(prescription, "pk", prescription)
    locked = Prescription.objects.select_for_update().filter(pk=prescription_id).first()
    if locked is None:
        raise SaleError("Prescription not found.")
    if locked.status != "pending":
        raise SaleError(f"Only a pending prescription can be processed. Current status: {locked.status}")

    patient_id = getattr(patient, "pk", patient)
    if patient_id is not None and patient_id != locked.patient_id:
        raise SaleError("Prescription does not belong to the specified patient.")

    return locked, locked.patient
    # If no patient is sent, the sale takes the prescription’s patient automatically.

def _plan_allocations(cleaned_items, today):
    """
    This function answers one question: “For each requested medicine and quantity, 
    which batches will supply it, and at what price?” It reads and locks, but never writes. 
    Its output is a plan (a list) that create_sale executes later. 
    Keeping planning separate from writing is what lets a failure here leave nothing to undo.
    """
    medicine_ids = [medicine_id for medicine_id, _ in cleaned_items]

    medicines = Medicine.objects.in_bulk(medicine_ids)
    missing = [mid for mid in medicine_ids if mid not in medicines]
    if missing:
        raise SaleError(f"Unknown medicine id(s): {missing}.")

    batches = (
        Batch.objects.select_for_update()
        .filter(
            medicine_id__in=medicine_ids,
            quantity_remaining__gt=0,
            expiry_date__gte=today,  # use __gt if expiry day itself is unsellable
        )
        .order_by("medicine_id", "expiry_date", "id")
    )
    by_medicine = defaultdict(list)
    for batch in batches:
        by_medicine[batch.medicine_id].append(batch)

    # Pass 1: check every line before allocating anything
    shortages = []
    for medicine_id, quantity in cleaned_items:
        available = sum(b.quantity_remaining for b in by_medicine[medicine_id])
        if available < quantity:
            shortages.append(
                f"{medicines[medicine_id].name}: requested {quantity}, available {available}"
            )
    if shortages:
        raise SaleError("Insufficient stock. " + "; ".join(shortages))

    # Pass 2: walk batches earliest-expiry first
    plan = []
    for medicine_id, quantity in cleaned_items:
        medicine = medicines[medicine_id]
        if medicine.price is None:
            raise SaleError(f"{medicine.name} has no selling price set.")

        remaining = quantity
        takes = []
        for batch in by_medicine[medicine_id]:
            if remaining == 0:
                break
            take = min(batch.quantity_remaining, remaining)
            takes.append((batch, take))
            remaining -= take

        plan.append({
            "medicine": medicine,
            "quantity": quantity,
            "unit_price": _money(medicine.price),
            "takes": takes,
        })
    return plan

def create_sale(
        *,
        cashier,
        items,
        discount=0,
        payment_method=PaymentMethod.CASH,
        patient=None,
        prescription=None,
):
    with transaction.atomic():
        today = timezone.localdate()
        year = today.year #captured once, then reused for the invoice number

        cleaned, discount = validate_sale_input(items, discount)
        prescription, patient = _resolve_prescription(prescription, patient)
        plan = _plan_allocations(cleaned, today)

        subtotal = sum((entry["quantity"] * entry["unit_price"] for entry in plan), Decimal("0.00"))
        subtotal = _money(subtotal)

        if discount > subtotal:
            raise SaleError("Discount cannot exceed subtotal.")
        total = subtotal - discount
        total = _money(total)

        # Everything below this line writes. Validation is already done.
        sale = Sale.objects.create(
            cashier=cashier,
            patient=patient,
            prescription=prescription,
            status=SaleStatus.COMPLETED,
            subtotal=subtotal,
            discount=discount,
            total=total,
            payment_method=payment_method,
        )

        for entry in plan:
            item = SaleItem(
                sale=sale,
                medicine=entry["medicine"],
                quantity=entry["quantity"],
                unit_price=entry["unit_price"],
            )
            item.save() # computes line_total

            allocations = []
            for batch, take in entry["takes"]:
                updated = Batch.objects.filter(
                    pk=batch.pk, quantity_remaining__gte=take
                ).update(quantity_remaining=F('quantity_remaining') - take)
                if updated != 1:
                    raise SaleError(f"Failed to allocate {take} units from batch {batch.pk}. Please retry.")
                allocations.append(SaleItemAllocation(
                    sale_item=item,
                    batch=batch,
                    quantity=take
                ))
            SaleItemAllocation.objects.bulk_create(allocations)

        if prescription is not None:
            Prescription.objects.filter(pk=prescription.pk).update(status="dispensed")

        assign_invoice_number(sale, year)
        return sale

def get_sale_for_response(sale_id):
    return Sale.objects.select_related('cashier', 'patient')\
        .prefetch_related('items__allocations__batch__medicine', 'items__medicine')\
        .get(pk=sale_id)

def void_sale(*, sale, user, reason):
    reason = (reason or "").strip()
    if not reason:
        raise SaleError("A reason must be provided for cancelling the sale.")

    with transaction.atomic():
        sale_id = getattr(sale, 'pk', sale)
        locked = Sale.objects.select_for_update().filter(pk=sale_id).first()
        if locked is None:
            raise SaleError("Sale not found.")
        if locked.status != SaleStatus.COMPLETED:
            raise SaleError(f"Only a completed sale can be voided. Current status: {locked.status}")

        prescription = None
        if locked.prescription_id is not None:
            prescription = Prescription.objects.select_for_update().get(pk=locked.prescription_id)

        to_return = defaultdict(int)
        rows = SaleItemAllocation.objects.filter(sale_item__sale_id=locked.pk).values_list('batch_id', 'quantity')
        for batch_id, quantity in rows:
            to_return[batch_id] += quantity

        if not to_return:
            raise SaleError("No allocations found for this sale.")

        batch_ids = sorted(to_return)
        list(Batch.objects.select_for_update().filter(pk__in=batch_ids).order_by('pk'))

        for batch_id in batch_ids:
            updated = Batch.objects.filter(pk=batch_id).update(quantity_remaining=F('quantity_remaining') + to_return[batch_id])
            if updated != 1:
                raise SaleError(f"Failed to return {to_return[batch_id]} units to batch {batch_id}. Please retry.")

        locked.status = SaleStatus.CANCELLED
        locked.cancelled_at = timezone.now()
        locked.cancelled_by = user
        locked.cancel_reason = reason
        locked.save(update_fields=['status', 'cancelled_at', 'cancelled_by', 'cancel_reason'])

        if prescription is not None and prescription.status == "dispensed":
            Prescription.objects.filter(pk=prescription.pk).update(status="pending")

        return locked
