from typing import List

from django.db import models
from django.db.models import F, Func, QuerySet, Sum, Window
from django.db.models.functions import TruncDay

from src.business.models import Customer, Order

from ..base import BasicAnalytics


class NestedSum(Func):
    """Агрегація SUM із підтримкою використання всередині віконних функцій (Window)."""

    function = 'SUM'
    window_compatible = True


class LTV(BasicAnalytics):
    """Розраховує накопичувальний дохід на клієнта (Customer Lifetime Value) за допомогою віконної функції Window(Sum)."""

    _table: models.Model = Order
    _standart_pre_values = ['customer', 'total_price', 'order_date']
    _standart_post_values = ['cumulative_revenue', 'customer', 'days', 'total_price']
    _standart_order = ['order_date']
    _additional_cols = ['cumulative_revenue']
    _format_map = {
        'date': ('days', lambda x: x.strftime('%Y-%m-%d')),
        'cm_revenue': ('cumulative_revenue', lambda x: float(x)),
        'revenue': ('total_price', lambda x: float(x))
    }

    _graphs = 'customer'
    _x_axis = 'days'

    __customer_cache = {}

    def formulating(self, format_map=None, graphs=None, x_axis=None, **kwards):
        """Попередньо завантажує email клієнтів одним запитом (щоб уникнути N+1) і формує JSON-відповідь."""
        if not self._result.exists() and not self._listed_result:
            return []

        unique_customers = {row['customer'] for row in self._listed_result} if self._listed_result else {row.customer for row in self._result}
        self.__customer_cache = {customer.id: customer.email for customer in Customer.objects.filter(id__in=unique_customers).only('email')}
        return super().formulating(format_map=format_map, graphs=graphs, x_axis=x_axis, **kwards)

    def _format_graph_key(self, key: str, value):
        """Перетворює ID клієнта на його email із попередньо завантаженого кешу (або повертає 'Unknown'/'Unknown_Customer')."""
        if value is None:
            return "Unknown"

        if key == 'customer':
            return self.__customer_cache.get(value, "Unknown_Customer")

        return str(value)

    _pre_pipeline: List[str] = ['_pre_stories', '_pre_statuses', '_pre_dates', '_pre_values', '_pre_unique_dates', '_pre_group_and_limit']

    def _pre_unique_dates(self):
        """При unique_dates=True агрегує замовлення клієнта по днях у total_prices і оновлює _standart_post_values та _format_map."""
        if self._extra_params.get('unique_dates', False):
            self._result = self._result.annotate(
                days=TruncDay('order_date')
            ).values(
                'customer', 'days'
            ).annotate(
                total_prices=Sum('total_price')
            )
            self._standart_post_values = ['cumulative_revenue', 'customer', 'days', 'total_prices']
            self._format_map = {
                **self._format_map,
                'revenue': ('total_prices', lambda x: float(x))
            }

    @BasicAnalytics.modificator_decorater
    def func(self, **kwards) -> QuerySet:
        if self._extra_params.get('unique_dates', False):
            win_expr = NestedSum(Sum('total_price'))
            dates = 'days'
        else:
            win_expr = Sum('total_price')
            dates = 'order_date'

        self._result = self._result.annotate(
            cumulative_revenue=Window(
                expression=win_expr,
                partition_by=F('customer'),
                order_by=F(dates).asc()
            ),
        )

        if not self._extra_params.get('unique_dates', False):
            self._result = self._result.annotate(days=TruncDay('order_date'))
