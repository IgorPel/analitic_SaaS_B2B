from collections import defaultdict

from django.db import models
from django.db.models import (
    Count,
    ExpressionWrapper,
    IntegerField,
    OuterRef,
    QuerySet,
    Subquery,
)
from django.db.models.functions import ExtractMonth, ExtractYear, TruncMonth

from src.business.models import Order

from ..base import BasicAnalytics


class CohortAnalyze(BasicAnalytics):
    """Розраховує щомісячне утримання клієнтів (Cohort Retention) відносно місяця їхнього першого замовлення."""

    _table: models.Model = Order

    _standart_pre_values = ['customer_id', 'order_date']
    _standart_post_values = ['cohort_month', 'delta', 'users_count']
    _standart_order = ['cohort_month', 'delta', 'users_count']
    _additional_cols = ['cohort_month', 'order_month', 'delta', 'users_count']

    @BasicAnalytics.modificator_decorater
    def func(self, **kwards) -> QuerySet:
        """Визначає місяць першого замовлення кожного клієнта, обчислює зсув delta (у місяцях) і кількість унікальних клієнтів."""
        base_qs = self._result

        first_order_subquery = base_qs.filter(
            customer_id=OuterRef("customer_id")
        ).order_by("order_date").values("order_date")[:1]

        self._result.filter(
            customer_id=OuterRef("customer_id")
        ).order_by("order_date").values("order_date")[:1]

        self._result = base_qs.annotate(
            cohort_date=Subquery(first_order_subquery)
        ).filter(
            cohort_date__isnull=False
        ).annotate(
            cohort_month=TruncMonth('cohort_date'),
            order_month=TruncMonth('order_date')
        ).annotate(
            delta=ExpressionWrapper(
                (ExtractYear('order_month') - ExtractYear('cohort_month')) * 12 +
                (ExtractMonth('order_month') - ExtractMonth('cohort_month')),
                output_field=IntegerField()
            )
        ).values('cohort_month', 'delta').annotate(
            users_count=Count('customer_id', distinct=True)
        )

    def formulating(self):
        """Конвертує кількість користувачів за когортами й місяцями (delta) у відсотки утримання відносно нульового місяця (delta == 0)."""
        grouped_cohorts = defaultdict(dict)
        for row in self._result:
            cohort_name = row['cohort_month'].strftime('%b %Y')
            delta = row['delta']
            count = row['users_count']

            grouped_cohorts[cohort_name][delta] = count

        final_json = []

        for cohort, deltas in grouped_cohorts.items():
            cohort_size = deltas.get(0, 0)

            if cohort_size == 0:
                continue

            retention_rates = []

            max_delta = max(deltas.keys())

            for d in range(max_delta + 1):
                users_at_delta = deltas.get(d, 0)
                percent = round((users_at_delta / cohort_size) * 100, 1)
                retention_rates.append(percent)

            final_json.append({
                "cohort": cohort,
                "cohort_size": cohort_size,
                "retention": retention_rates
            })

        return final_json
