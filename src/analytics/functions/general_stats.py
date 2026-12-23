from django.db import models
from django.db.models import Avg, Count, QuerySet, Sum

from src.business.models import Order

from ..base import BasicAnalytics


class GeneralStats(BasicAnalytics):
    """Агрегує загальну статистику по замовленнях (Order): сумарний виторг, кількість замовлень і середній чек."""

    _table: models.Model = Order
    _standart_values = ['total_revenue', 'total_orders', 'avarage_order_price']
    _standart_order = ['total_revenue']
    _additional_cols = ['total_revenue', 'total_orders', 'avarage_order_price']

    @BasicAnalytics.modificator_decorater
    def func(self, **kwards) -> QuerySet:
        self._result = self._result.annotate(
            total_revenue=Sum('total_price'),
            total_orders=Count('id'),
            avarage_order_price=Avg('total_price')
        )
