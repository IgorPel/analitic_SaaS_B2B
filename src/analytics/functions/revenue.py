from django.db import models
from django.db.models import QuerySet
from django.db.models.functions import TruncDay

from src.business.models import Order

from ..base import BasicAnalytics


class Revenue(BasicAnalytics):
    """Розраховує щоденний виторг за замовленнями (Order) через TruncDay та Sum."""

    _table: models.Model = Order
    _standart_pre_values = ['order_date', 'total_price']
    _standart_post_values = ['days', 'revenue']
    _standart_order = ['days']
    _additional_cols = ['days', 'revenue']
    _format_map = {
        'date': ('days', lambda x: x.strftime('%Y-%m-%d')),
        'revenue': ('revenue', lambda x: float(x))
    }

    @BasicAnalytics.modificator_decorater
    def func(self, **kwards) -> QuerySet:
        self._result = self._result.annotate(
            days=TruncDay('order_date'),
        ).values(
            'days'
        ).annotate(
            revenue=models.Sum('total_price')
        )
