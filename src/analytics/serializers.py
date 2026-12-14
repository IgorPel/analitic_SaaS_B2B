from datetime import datetime, time, timedelta

from django.utils import timezone
from rest_framework import serializers

from src.business.models import Order, Product, Store


class AnalyticsSerializer(serializers.Serializer):
    start_date = serializers.DateField(required=False)
    end_date = serializers.DateField(required=False)
    stores_id = serializers.ListField(child=serializers.UUIDField(), required=False)
    product_id = serializers.UUIDField(required=False)
    top = serializers.IntegerField(required=False)
    limits = serializers.IntegerField(required=False)

    formation = serializers.ChoiceField(
        choices=['LINE', 'BAR', 'PIE', 'TABLE'],
        required=False
    )

    statuses = serializers.ListField(
        child=serializers.ChoiceField(
            choices=Order.Status.choices
        ),
        required=False
    )

    orders_by = serializers.ListField(child=serializers.CharField(), required=False, default=list)
    fields = serializers.ListField(child=serializers.CharField(), required=False, default=list)
    group_and_limit = serializers.JSONField(required=False)
    fill_blank = serializers.JSONField(required=False)
    unique_dates = serializers.BooleanField(required=False)
    graphs = serializers.CharField(max_length=255, required=False)
    x_axis = serializers.CharField(max_length=255, required=False)


    def _check_allowed_fields(self, value_list):
        """Універсальний метод для перевірки списку полів (fields та orders_by)"""
        allowed = self.context.get('fields', [])
        table_name = self.context.get('name', 'Table')
        for field in value_list:
            clean_field = field.lstrip('-')
            if clean_field not in allowed:
                raise serializers.ValidationError(f"{table_name} didn't have '{field}' field.")

        return value_list

    def validate_fields(self, value):
        return self._check_allowed_fields(value)

    def validate_orders_by(self, value):
        return self._check_allowed_fields(value)

    def validate_product_id(self, value):
        if not Product.objects.filter(id=value, store__company=self.context['company']).exists():
            raise serializers.ValidationError("Product does not exist.")

        return value

    def validate_stores_id(self, value):
        unique_stores = set(value)
        existing_stores = set(Store.objects.filter(id__in=unique_stores, company=self.context['company']).values_list('id', flat=True))
        missing = unique_stores - existing_stores
        if missing:
            raise serializers.ValidationError(f"Stores: {missing}; do not exist or do not belong to the company.")

        return value

    def validate_start_date(self, value):
        if value > timezone.now().date():
            raise serializers.ValidationError("Start date cannot be in the future.")

        return value


    def validate(self, data):
        start_date = data.get('start_date')
        end_date = data.get('end_date')

        if not start_date and not end_date:
            end_date = timezone.now().date()
            start_date = end_date - timedelta(days=30)
        elif start_date and end_date and start_date > end_date:
            raise serializers.ValidationError("Start date cannot be greater than end date.")

        if start_date:
            data['start_date'] = timezone.make_aware(datetime.combine(start_date, time.min))

        if end_date:
            data['end_date'] = timezone.make_aware(datetime.combine(end_date, time.max))

        return data


