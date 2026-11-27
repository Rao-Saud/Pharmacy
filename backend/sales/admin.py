from django.contrib import admin
from .models import Sale, SaleItem, SaleItemAllocation

# Register your models here.
class SaleItemInline(admin.TabularInline):
    model = SaleItem
    extra = 1

@admin.register(Sale)
class SaleAdmin(admin.ModelAdmin):
    readonly_fields = ['invoice_number', 'status', 'payment_method', 'subtotal', 'discount', 'total', 'created_at', 'cashier', 'patient', 'prescription']
    list_display = ['invoice_number', 'cashier', 'status', 'total', 'created_at']
    list_filter = ['status', 'payment_method', 'created_at']
    search_fields = ['invoice_number']
    list_select_related = ['cashier']
    def get_inlines(self, request, obj=None):
        return [SaleItemInline] if obj else []
    

@admin.register(SaleItem)
class SaleItemAdmin(admin.ModelAdmin):
    readonly_fields = ['sale', 'medicine', 'quantity', 'unit_price', 'line_total']

@admin.register(SaleItemAllocation)
class SaleItemAllocationAdmin(admin.ModelAdmin):
    readonly_fields = ['sale_item', 'batch', 'quantity']