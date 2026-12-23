from django.db import models
from django.db.models import F, QuerySet, Sum

from src.business.models import Order, OrderItem

from ..base import BasicAnalytics


class TopsCategories(BasicAnalytics):
    """Агрегує сумарний виторг (quantity * price_at_purchase) у розрізі назв категорій товарів."""

    _table: models.Model = OrderItem
    _standart_post_values = ['category_name', 'total_revenue']
    _standart_pre_values = ['product', 'quantity', 'price_at_purchase']
    _standart_order = ['-total_revenue']
    _additional_cols = ['category_name', 'total_revenue']

    _graphs = None

    _format_map = {
        'category_name': ('category_name', lambda x: str(x)),
        'total_revenue': ('total_revenue', lambda x: float(x) if x is not None else 0.0)
    }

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
        self._result = self._result.values(
            category_name=F('product__category__name')
        ).annotate(
            total_revenue=Sum(F('quantity') * F('price_at_purchase'))
        )
