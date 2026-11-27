from django.shortcuts import render
from rest_framework import viewsets, mixins
from django.db.models import Count
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError
from rest_framework.decorators import action
from .models import Sale
from .serializers import SaleSerializer, SaleVoidSerializer, SaleListSerializer
from .services import void_sale, SaleError, get_sale_for_response
from accounts.permissions import IsAdmin, IsPharmacist, IsCashier

# Create your views here.
class SaleViewSet(mixins.ListModelMixin,
                  mixins.CreateModelMixin,
                  mixins.RetrieveModelMixin,
                  viewsets.GenericViewSet):
    search_fields = ['invoice_number']
    ordering_fields = ['created_at', 'total']
    ordering = ['-created_at']
    filterset_fields = ['created_at']

    # def get_permissions(self):
    #     if self.action == 'void':
    #         return [IsAdmin() | IsPharmacist()]
    #     return [IsAdmin() | IsPharmacist() | IsCashier()]

    def get_serializer_class(self):
        if self.action == 'list':
            return SaleListSerializer
        return SaleSerializer

    def get_queryset(self):
        queryset = Sale.objects.select_related('cashier', 'patient', 'cancelled_by')

        if self.action == 'list':
            queryset = queryset.annotate(item_count=Count('items'))
        else:
            queryset = queryset.prefetch_related('items__medicine', 'items__allocations__batch__medicine')

        user = self.request.user
        if user.role == 'cashier':
            queryset = queryset.filter(cashier=user)

        return queryset

    @action(detail=True, methods=['post'])
    def void(self, request, pk=None):
        sale = self.get_object()

        serializer = SaleVoidSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            void_sale(
                sale=sale,
                user=request.user,
                reason=serializer.validated_data['reason'],
            )
        except SaleError as e:
            raise ValidationError({'detail': str(e)})

        refreshed = get_sale_for_response(sale.pk)
        return Response(SaleSerializer(refreshed, context=self.get_serializer_context()).data)
    