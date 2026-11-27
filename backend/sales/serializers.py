from rest_framework import serializers
from .models import Sale, SaleItem, SaleItemAllocation, PaymentMethod
from inventory.models import Medicine, Patient, Prescription
from .services import create_sale, get_sale_for_response, SaleError

class SaleItemAllocationSerializer(serializers.ModelSerializer):
    batch_number = serializers.CharField(source='batch.batch_number', read_only=True)
    expiry_date = serializers.DateField(source='batch.expiry_date', read_only=True)
    form = serializers.CharField(source='batch.medicine.form', read_only=True)

    class Meta:
        model = SaleItemAllocation
        fields = ['batch', 'batch_number', 'expiry_date', 'form', 'quantity']
        read_only_fields = fields

class SaleItemSerializer(serializers.ModelSerializer):
    medicine = serializers.PrimaryKeyRelatedField(queryset=Medicine.objects.all())
    medicine_name = serializers.CharField(source='medicine.name', read_only=True)
    quantity = serializers.IntegerField(min_value=1)
    allocations = SaleItemAllocationSerializer(many=True, read_only=True)
    


    class Meta:
        model = SaleItem
        fields = ['id', 'medicine', 'medicine_name', 'quantity', 'unit_price', 'line_total', 'allocations']
        read_only_fields = ['id','unit_price', 'line_total']


class SaleSerializer(serializers.ModelSerializer):
    items = SaleItemSerializer(many=True, allow_empty=False)
    discount = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=0, default=0, required=False)
    payment_method = serializers.ChoiceField(choices=PaymentMethod.choices, default=PaymentMethod.CASH)
    patient = serializers.PrimaryKeyRelatedField(queryset=Patient.objects.all(), required=False, allow_null=True)
    prescription = serializers.PrimaryKeyRelatedField(queryset=Prescription.objects.all(), required=False, allow_null=True)
    cashier_name = serializers.StringRelatedField(source='cashier', read_only=True)
    cancelled_by_name = serializers.StringRelatedField(source='cancelled_by', read_only=True)

    class Meta:
        model = Sale
        fields = [
            "id",
            "invoice_number",
            "cashier",
            "cashier_name",
            "patient",
            "prescription",
            "status",
            "payment_method",
            "subtotal",
            "discount",
            "total",
            "created_at",
            "cancelled_at",
            "cancelled_by",
            "cancelled_by_name",
            "cancel_reason",
            "items",
        ]
        read_only_fields = [
            "id",
            "invoice_number",
            "cashier",
            "status",
            "subtotal",
            "total",
            "created_at",
            "cancelled_at",
            "cancelled_by",
            "cancel_reason",
        ]

    def validate_items(self, items):
        if not items:
            raise serializers.ValidationError("At least one sale item is required.")

        seen = set()
        for item in items:
            medicine_id = item['medicine'].pk
            if medicine_id in seen:
                raise serializers.ValidationError("The same medicine appears more than once.")
            seen.add(medicine_id)

        return items

    def create(self, validated_data):
        request = self.context.get('request')
        user = getattr(request, 'user', None)
        if user is None or not user.is_authenticated:
            raise serializers.ValidationError({"detail": "An authenticated user is required to create a sale."})

        items = [{'medicine': item['medicine'], 'quantity': item['quantity']} for item in validated_data['items']]

        try:
            sale = create_sale(
                cashier=user,
                patient=validated_data.get('patient'),
                prescription=validated_data.get('prescription'),
                payment_method=validated_data.get('payment_method', PaymentMethod.CASH),
                discount=validated_data.get('discount', 0),
                items=items
            )
        except SaleError as e:
            raise serializers.ValidationError({"detail": str(e)})

        return get_sale_for_response(sale.pk)

    def update(self, instance, validated_data):
        raise serializers.ValidationError({"detail": "Updating a sale is not allowed. Cancel the sale and create a new one instead."})

class SaleListSerializer(serializers.ModelSerializer):
    cashier_name = serializers.StringRelatedField(source='cashier', read_only=True)
    patient_name = serializers.StringRelatedField(source='patient', read_only=True)
    item_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Sale
        fields = [
            "id",
            "invoice_number",
            "status",
            "payment_method",
            "cashier",
            "cashier_name",
            "patient",
            "patient_name",
            "subtotal",
            "discount",
            "total",
            "item_count",
            "created_at",
        ]
        read_only_fields = fields

class SaleVoidSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=255, required=True)