from django.db import models
from django.db.models import Count, QuerySet

from src.business.models import Order, OrderItem

from ..base import BasicAnalytics


class AnalyzeSales(BasicAnalytics):
    """Аналізує продажі позицій (OrderItem) у розрізі ціни покупки: кількість проданих одиниць і унікальних замовлень; очікує products_id у func()."""

    _table: models.Model = OrderItem
    _standart_pre_values = ['product', 'quantity', 'order', 'price_at_purchase']
    _standart_post_values = ['price_at_purchase', 'total_units_sold']
    _standart_order = ['-price_at_purchase']
    _additional_cols = ['total_units_sold', 'total_orders']
    _format_map = {
        'price_at_purchase': ('price_at_purchase', lambda x: float(x)),
        'units': ('total_units_sold', lambda x: float(x)),
    }
    _per = 'product'

    def _pre_stories(self):
        if self.stores:
            self._result = self._result.filter(order__store_id__in=self.stores)

    def _pre_statuses(self):
        if self.statuses:
            self._result = self._result.filter(order__status__in=self.statuses)
        else:
            self._result = self._result.filter(order__status=Order.Status.COMPLETED)

    @BasicAnalytics.modificator_decorater
    def func(self, **kwards) -> QuerySet:
        products = kwards.get('products_id')
        if not products:
            return None
        self._result = self._result.filter(product__in=products)
        self._result = self._result.values(
            'price_at_purchase'
        ).annotate(
            total_units_sold=models.Sum('quantity'),
            total_orders=Count('order', distinct=True)
        )
