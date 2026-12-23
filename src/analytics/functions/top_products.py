from django.db import models
from django.db.models import F, QuerySet, Sum

from src.business.models import Order, OrderItem

from ..base import BasicAnalytics


class TopsProducts(BasicAnalytics):
    """Формує рейтинг товарів (OrderItem) за сумою продажів (quantity * price_at_purchase); за замовчуванням обмежує топ-5."""

    _table: models.Model = OrderItem
    _standart_values = ['product_name', 'total_units_sold']
    _standart_order = ['-total_units_sold']
    _additional_cols = ['product_name', 'total_units_sold']

    def _pre_stories(self):
        if self.stores:
            self._result = self._result.filter(order__store_id__in=self.stores)

    def _pre_statuses(self):
        if self.statuses:
            self._result = self._result.filter(order__status__in=self.statuses)
        else:
            self._result = self._result.filter(order__status=Order.Status.COMPLETED)

    def _post_limit(self):
        if self._limit:
            self._result = self._result[:self._limit]
        else:
            self._result = self._result[:5]

    @BasicAnalytics.modificator_decorater
    def func(self, **kwards) -> QuerySet:
        self._result = self._result.values(
            'product__name'
        ).annotate(
            total_units_sold=Sum(F('quantity') * F('price_at_purchase'))
        )
