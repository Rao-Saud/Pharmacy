from django.db import models
from django.utils import timezone
from accounts.models import CustomUser
from inventory.models import Patient
from inventory.models import Prescription, Medicine, Batch
from django.core.validators import MinValueValidator
from decimal import Decimal
from django.db import transaction

# Create your models here.
class SaleStatus(models.TextChoices):
    COMPLETED = "completed", "Completed"
    CANCELLED = "cancelled", "Cancelled"

class PaymentMethod(models.TextChoices):
    CASH = "cash", "Cash"
    CARD = "card", "Card"
    OTHER = "other", "Other"

class Sale(models.Model):
    invoice_number = models.CharField(max_length=20, unique=True, null=True, editable=False)
    cashier = models.ForeignKey(CustomUser, on_delete=models.PROTECT, db_index=True, related_name="cashier_sales")
    patient = models.ForeignKey(Patient, on_delete=models.PROTECT, null=True, blank=True, related_name="sales")
    prescription = models.ForeignKey(Prescription, on_delete=models.PROTECT, null=True, blank=True, related_name="sales")
    status = models.CharField(max_length=20, choices=SaleStatus.choices, default=SaleStatus.COMPLETED, db_index=True)
    payment_method = models.CharField(max_length=20, choices=PaymentMethod.choices, default=PaymentMethod.CASH)
    subtotal = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(0)])
    discount = models.DecimalField(max_digits=10, decimal_places=2, default=0, validators=[MinValueValidator(0)])
    total = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(0)])
    created_at = models.DateTimeField(default=timezone.now, editable=False, db_index=True)
    cancelled_at = models.DateTimeField(null=True, blank=True, editable=False)
    cancelled_by = models.ForeignKey(CustomUser, on_delete=models.PROTECT, null=True, blank=True, editable=False, related_name="cancelled_sales")
    cancel_reason = models.CharField(max_length=255, null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            # 1. Base values must be non-negative
            models.CheckConstraint(condition=models.Q(subtotal__gte=0), name="subtotal_non_negative"),
            models.CheckConstraint(condition=models.Q(discount__gte=0), name="discount_non_negative"),
            models.CheckConstraint(condition=models.Q(total__gte=0), name="total_non_negative"),
            
            # 2. Logic: Discount can equal the subtotal (100% off), but cannot exceed it
            models.CheckConstraint(
                condition=models.Q(discount__lte=models.F('subtotal')), 
                name="discount_not_exceed_subtotal"
            ),
            
            # 3. Logic: Total must accurately reflect the applied discount
            models.CheckConstraint(
                condition=models.Q(total__gte=models.F('subtotal') - models.F('discount')), 
                name="total_correct"
            ),
        ]

    def __str__(self):
        return f"Sale #{self.id} - Invoice: {self.invoice_number if self.invoice_number else 'N/A'}"

class SaleItem(models.Model):
    sale = models.ForeignKey(Sale, on_delete=models.CASCADE, related_name="items")
    medicine = models.ForeignKey(Medicine, on_delete=models.PROTECT, related_name="sale_items")
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    unit_price = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(0)])
    line_total = models.DecimalField(max_digits=12, decimal_places=2, editable=False, default=0, validators=[MinValueValidator(0)])

    def save(self, *args, **kwargs):
        if not self.unit_price and self.medicine:
            self.unit_price = self.medicine.price

        if self.quantity and self.unit_price:
            total = Decimal(self.quantity) * Decimal(self.unit_price)
            # total.quantize ensures the line total has two decimal places
            self.line_total = total.quantize(Decimal("0.01"))
        else:
            self.line_total = Decimal("0.00")
        super().save(*args, **kwargs)

    class Meta:
        ordering = ['id']
        constraints = [
            models.UniqueConstraint(fields=["sale", "medicine"], name="unique_sale_medicine"),
            models.CheckConstraint(condition=models.Q(quantity__gte=1), name="sale_item_quantity_positive"),
            models.CheckConstraint(condition=models.Q(unit_price__gte=0), name="sale_item_unit_price_non_negative"),
            models.CheckConstraint(condition=models.Q(line_total__gte=0), name="sale_item_line_total_non_negative"),
        ]

class SaleItemAllocation(models.Model):
    sale_item = models.ForeignKey(SaleItem, on_delete=models.CASCADE, related_name="allocations")
    batch = models.ForeignKey(Batch, on_delete=models.PROTECT, related_name="sale_allocations")
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["sale_item", "batch"], name="unique_sale_item_batch"),
            models.CheckConstraint(condition=models.Q(quantity__gte=1), name="sale_item_allocation_quantity_positive"),
        ]