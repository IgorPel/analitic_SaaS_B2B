import hashlib
import json
import uuid

from django.core.cache import cache
from django.db.models import Max as DjangoMax
from django.db.models import Min as DjangoMin
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from src.business.models import Order, Store

from .base import BasicAnalytics
from .cache_utils import get_company_cache_version
from .functions import (
    LTV,
    AnalyzeSales,
    GeneralStats,
    Revenue,
    TopsCategories,
    TopsProducts,
)
from .serializers import AnalyticsSerializer


def fetch_with_cache(AnalyticClass: BasicAnalytics, company, prefix, **kwargs):
    """Отримує результат аналітики через версіонований per-company кеш Redis (TTL 900с).

    Ключ формується у вигляді analytics:<company_id>:v<version>:<prefix>:<params_hash>.
    При промаху кешу виконує AnalyticClass.func() та AnalyticClass.formulating() і зберігає результат.
    """
    version = get_company_cache_version(company.id)

    # Стабільний хеш параметрів запиту для ключа кешу
    params_str = json.dumps(kwargs, sort_keys=True, default=str)
    params_hash = hashlib.sha256(params_str.encode("utf-8")).hexdigest()[:16]

    cache_key = f"analytics:{company.id}:v{version}:{prefix}:{params_hash}"

    cached_data = cache.get(cache_key)
    if cached_data is not None:
        return cached_data

    # Cache miss: обчислюємо аналітику з БД та записуємо у кеш на 15 хвилин
    som = AnalyticClass(company=company, **kwargs)
    som.func()
    db_result = som.formulating(**kwargs)

    cache.set(cache_key, db_result, timeout=900)
    return db_result

class AnalyzeBasic(APIView):
    """Базовий GET-ендпоінт для аналітичних метрик із валідацією параметрів і кешуванням.

    Підкласи задають атрибут _analyzing_class (нащадок BasicAnalytics).
    """

    permission_classes = [IsAuthenticated]
    _analyzing_class : BasicAnalytics = None

    def get(self, request):
        """Валідує query-параметри через AnalyticsSerializer, підставляє всі магазини компанії за замовчуванням і повертає {"data": ..., "message": "Result"}."""

        company = request.user.companies.first()

        serializer = AnalyticsSerializer(
            data=request.query_params,
            context={
                'fields': self._analyzing_class.possible_fields(),
                'name': f"{self._analyzing_class.AnalyzedTable()} in {self._analyzing_class.__name__}",
                'company': company
            }
        )
        serializer.is_valid(raise_exception=True)

        validated = dict(serializer.validated_data)
        # Якщо stores_id не передано, обмежуємо вибірку всіма магазинами компанії (або повертаємо порожній результат)
        if not validated.get('stores_id'):
            if not company:
                return Response({"data": [], "message": "Result"}, status=status.HTTP_200_OK)
            company_stores = list(Store.objects.filter(company=company).values_list('id', flat=True))
            if not company_stores:
                return Response({"data": [], "message": "Result"}, status=status.HTTP_200_OK)
            validated['stores_id'] = company_stores

        result = fetch_with_cache(
            AnalyticClass=self._analyzing_class,
            company=company,
            prefix=self._analyzing_class.__name__,
            **validated
        )

        return Response({
            "data": result,
            "message": "Result",
        }, status=status.HTTP_200_OK)


class RevenueChartAPIView(AnalyzeBasic):
    """GET /analytics/revenue/ — щоденний виторг за замовленнями (клас Revenue)."""

    _analyzing_class = Revenue
class LTVChartAPIView(AnalyzeBasic):
    """GET /analytics/ltv/ — накопичувальний дохід на клієнта (клас LTV)."""

    _analyzing_class = LTV
class AnalyzeSalesAPIView(AnalyzeBasic):
    """GET /analytics/analyze-sales/ — продажі товарів у розрізі ціни покупки (клас AnalyzeSales)."""

    _analyzing_class = AnalyzeSales

class GeneralStatsAPIView(AnalyzeBasic):
    """GET /analytics/general-stats/ — загальна статистика замовлень (клас GeneralStats)."""

    _analyzing_class = GeneralStats
class TopProducts(AnalyzeBasic):
    """GET /analytics/top-products/ — рейтинг товарів за сумою продажів (клас TopsProducts)."""

    _analyzing_class = TopsProducts
class TopCategories(AnalyzeBasic):
    """GET /analytics/top-categories/ — рейтинг категорій за виторгом (клас TopsCategories)."""

    _analyzing_class = TopsCategories

class DashboardPreferencesAPIView(APIView):
    """Керування конфігурацією віджетів дашборду компанії (Company.dashboard_preferences).

    Маршрути:
    - GET /analytics/dashboard-preferences/
    - POST /analytics/dashboard-preferences/
    - PATCH /analytics/dashboard-preferences/
    - DELETE /analytics/dashboard-preferences/<widget_id>/ (або ?id= / тіло {"id": ...})
    """

    permission_classes = [IsAuthenticated]

    def get(self, request):
        """Повертає масив віджетів компанії (200 OK); автоматично призначає UUID віджетам без поля id та зберігає зміни."""
        company = request.user.companies.first()
        if not company:
            return Response([])

        prefs = company.dashboard_preferences if isinstance(company.dashboard_preferences, list) else []
        updated = False
        for widget in prefs:
            if isinstance(widget, dict) and not widget.get("id"):
                widget["id"] = str(uuid.uuid4())
                updated = True

        if updated:
            company.dashboard_preferences = prefs
            company.save()

        return Response(company.dashboard_preferences)


    def post(self, request):
        """Додає новий об'єкт віджета до dashboard_preferences (автогенерація id при відсутності). Відповіді: 201, 400, 404."""
        company = request.user.companies.first()
        if not company:
            return Response(
                {"error": "Компанію не знайдено."},
                status=status.HTTP_404_NOT_FOUND
            )
        new_widget = request.data

        if not isinstance(new_widget, dict):
            return Response(
                {"error": "Очікується об'єкт конфігурації віджета."},
                status=status.HTTP_400_BAD_REQUEST
            )


        if "id" not in new_widget:
            new_widget["id"] = str(uuid.uuid4())


        prefs = company.dashboard_preferences if isinstance(company.dashboard_preferences, list) else []
        prefs.append(new_widget)
        company.dashboard_preferences = prefs
        company.save()

        return Response(
            {"status": "created", "widget": new_widget, "data": company.dashboard_preferences},
            status=status.HTTP_201_CREATED
        )

    def patch(self, request):
        """Повністю замінює масив віджетів dashboard_preferences (очікує list у тілі). Відповіді: 200, 400, 404."""
        company = request.user.companies.first()
        if not company:
            return Response(
                {"error": "Компанію не знайдено."},
                status=status.HTTP_404_NOT_FOUND
            )
        if not isinstance(request.data, list):
            return Response(
                {"error": "Очікується масив об'єктів віджетів."},
                status=status.HTTP_400_BAD_REQUEST
            )

        company.dashboard_preferences = request.data
        company.save()
        return Response({"status": "updated", "data": company.dashboard_preferences})

    def delete(self, request, widget_id=None):
        """Видаляє віджет за ID (із URL widget_id, query-параметра ?id= або тіла запиту). Відповіді: 200, 400, 404."""
        company = request.user.companies.first()
        if not company:
            return Response(
                {"error": "Компанію не знайдено."},
                status=status.HTTP_404_NOT_FOUND
            )

        target_id = widget_id or request.query_params.get("id") or (
            request.data.get("id") if isinstance(request.data, dict) else None
        )
        if not target_id:
            return Response(
                {"error": "Необхідно вказати ID віджета для видалення."},
                status=status.HTTP_400_BAD_REQUEST
            )

        prefs = company.dashboard_preferences if isinstance(company.dashboard_preferences, list) else []
        initial_len = len(prefs)
        company.dashboard_preferences = [
            w for w in prefs if str(w.get("id")) != str(target_id)
        ]

        if len(company.dashboard_preferences) == initial_len:
            return Response(
                {"error": "Віджет із зазначеним ID не знайдено."},
                status=status.HTTP_404_NOT_FOUND
            )

        company.save()
        return Response(
            {"status": "deleted", "id": str(target_id), "data": company.dashboard_preferences},
            status=status.HTTP_200_OK
        )


class DataRangeAPIView(APIView):
    """GET /analytics/data-range/ — доступний діапазон дат замовлень компанії (min_date, max_date)."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        """Приймає необов'язкові query-параметри stores_id (UUID[]) і statuses (за замовчуванням COMPLETED).

        Відповіді: 200 OK із {"min_date": ISO | None, "max_date": ISO | None}; 400 при некоректному UUID магазину.
        """
        company = request.user.companies.first()
        if not company:
            return Response({"min_date": None, "max_date": None})

        queryset = Order.objects.filter(store__company=company)

        store_ids = []
        for raw in request.query_params.getlist('stores_id'):
            try:
                store_ids.append(uuid.UUID(str(raw)))
            except ValueError:
                return Response(
                    {"error": f"Некоректний ID магазину: {raw}"},
                    status=status.HTTP_400_BAD_REQUEST
                )
        if store_ids:
            queryset = queryset.filter(store_id__in=store_ids)

        statuses = request.query_params.getlist('statuses')
        queryset = queryset.filter(status__in=statuses) if statuses else queryset.filter(status=Order.Status.COMPLETED)

        bounds = queryset.aggregate(min_date=DjangoMin('order_date'), max_date=DjangoMax('order_date'))
        return Response({
            "min_date": bounds['min_date'].date().isoformat() if bounds['min_date'] else None,
            "max_date": bounds['max_date'].date().isoformat() if bounds['max_date'] else None,
        })



