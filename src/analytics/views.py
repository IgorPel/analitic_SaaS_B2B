import hashlib
import json
import os
import uuid

from celery.result import AsyncResult
from django.conf import settings
from django.contrib.auth.models import User
from django.core.cache import cache
from django.db.models import Max as DjangoMax
from django.db.models import Min as DjangoMin
from rest_framework import generics, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Order

from .analytic_func import (
    LTV,
    AnalyzeSales,
    BasicAnalytics,
    GeneralStats,
    Revenue,
    TopsCategories,
    TopsProducts,
)
from .cache_utils import get_company_cache_version
from .models import ImportIssue, ImportTask, Store
from .serializers import (
    AnalyticsSerializer,
    FileUploadSerializer,
    ImportIssueSerializer,
    IssueObjectDetailSerializer,
    IssuesSerializer,
    RegisterSerializer,
    ResolveIssueSerializer,
    UserProfileSerializer,
)
from .tasks import process_sales_data, process_warehouse_data


class RegisterView(generics.CreateAPIView):
    queryset = User.objects.all()
    permission_classes = (AllowAny,)
    serializer_class = RegisterSerializer

def fetch_with_cache(AnalyticClass: BasicAnalytics, company, prefix, **kwargs):
    version = get_company_cache_version(company.id)

    params_str = json.dumps(kwargs, sort_keys=True, default=str)
    params_hash = hashlib.sha256(params_str.encode("utf-8")).hexdigest()[:16]

    cache_key = f"analytics:{company.id}:v{version}:{prefix}:{params_hash}"

    cached_data = cache.get(cache_key)
    if cached_data is not None:
        return cached_data

    som = AnalyticClass(company=company, **kwargs)
    som.func()
    db_result = som.formulating(**kwargs)

    cache.set(cache_key, db_result, timeout=900)
    return db_result

class AnalyzeBasic(APIView):

    permission_classes = [IsAuthenticated]
    _analyzing_class : BasicAnalytics = None

    def get(self, request):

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
    _analyzing_class = Revenue
class LTVChartAPIView(AnalyzeBasic):
    _analyzing_class = LTV
class AnalyzeSalesAPIView(AnalyzeBasic):
    _analyzing_class = AnalyzeSales

class GeneralStatsAPIView(AnalyzeBasic):
    _analyzing_class = GeneralStats
class TopProducts(AnalyzeBasic):
    _analyzing_class = TopsProducts
class TopCategories(AnalyzeBasic):
    _analyzing_class = TopsCategories

class SalesDataUploadView(APIView):
    parser_classes = (MultiPartParser, FormParser)
    permission_classes = [IsAuthenticated]

    def post(self, request, *args, **kwargs):
        serializer = FileUploadSerializer(data=request.data)
        if serializer.is_valid():

            company = request.user.companies.first()
            file_obj = serializer.validated_data['file']
            store_name = serializer.validated_data['store_name']
            store, created = Store.objects.get_or_create(name=store_name, company=company)


            file_name = f"{uuid.uuid4()}_{file_obj.name}"
            file_path = os.path.join(settings.MEDIA_ROOT, 'uploads', file_name)

            os.makedirs(os.path.dirname(file_path), exist_ok=True)

            with open(file_path, 'wb+') as destination:
                for chunk in file_obj.chunks():
                    destination.write(chunk)

            task = process_sales_data.delay(file_path, str(company.id), str(store.id), origin_file_name=file_obj.name)
            ImportTask.objects.get_or_create(
                task_id=task.id,
                company=company,
                store=store,
                defaults={'file_name': file_obj.name},
            )

            return Response({
                "message": "File uploaded successfully. Processing started.",
                "task_id": task.id
            }, status=status.HTTP_202_ACCEPTED)

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class StoreDataUploadView(APIView):
    parser_classes = (MultiPartParser, FormParser)
    permission_classes = [IsAuthenticated]

    def post(self, request, *args, **kwargs):

        company = request.user.companies.first()
        serializer = FileUploadSerializer(data=request.data)
        if serializer.is_valid():
            file_obj = serializer.validated_data['file']
            store_name = serializer.validated_data['store_name']

            store, created = Store.objects.get_or_create(name=store_name, company=company)


            file_name = f"{uuid.uuid4()}_{file_obj.name}"
            file_path = os.path.join(settings.MEDIA_ROOT, 'uploads', file_name)

            os.makedirs(os.path.dirname(file_path), exist_ok=True)

            with open(file_path, 'wb+') as destination:
                for chunk in file_obj.chunks():
                    destination.write(chunk)

            task = process_warehouse_data.delay(file_path, str(store.id), str(company.id), origin_file_name=file_obj.name)
            ImportTask.objects.get_or_create(
                task_id=task.id,
                company=company,
                store=store,
                defaults={'file_name': file_obj.name},
            )

            return Response({
                "message": "File uploaded successfully. Processing started.",
                "task_id": task.id
            }, status=status.HTTP_202_ACCEPTED)

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def check_task_status(request, task_id):
    company = request.user.companies.first()
    if not company:
        return Response(
            {'result': "Company not found for the current user.", 'task_id': task_id},
            status=status.HTTP_403_FORBIDDEN
        )

    # Перевіряємо по ImportTask, що таска існує і належить компанії користувача
    if not ImportTask.objects.filter(task_id=task_id, company=company).exists():
        return Response(
            {
                'result': "There are no tasks with the specified ID or they do not belong to the user's company.",
                'task_id': task_id,
            },
            status=status.HTTP_404_NOT_FOUND
        )

    task = AsyncResult(task_id)
    response = {
        'task_id': task_id,
        'status': task.status,
        'result': task.result if task.status != 'FAILURE' else str(task.result),
    }
    return Response(response, status=status.HTTP_200_OK)

class DashboardPreferencesAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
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
    permission_classes = [IsAuthenticated]

    def get(self, request):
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


class UserProfileAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        serializer = UserProfileSerializer(request.user)
        return Response(serializer.data)


class TaskIssuesAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        params = {
            'tasks_id': request.query_params.getlist('tasks_id'),
            'search': request.query_params.get('search', ''),
            'entity_type': request.query_params.get('entity_type', ''),
            'issue_type': request.query_params.get('issue_type', ''),
            'page': request.query_params.get('page', 1),
            'page_size': request.query_params.get('page_size', 25),
        }
        if not params['tasks_id']:
            params.pop('tasks_id')
        if not params['entity_type']:
            params.pop('entity_type')

        serializer = IssuesSerializer(request.user, data=params)
        serializer.is_valid(raise_exception=True)
        return Response(serializer.data['issues'])


class IssueObjectDetailAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        company = request.user.companies.first()
        params = {
            'entity_type': request.query_params.get('entity_type'),
            'store_id': request.query_params.get('store_id'),
            'object_id': request.query_params.get('object_id'),
        }
        tasks_id = request.query_params.getlist('tasks_id')
        if tasks_id:
            params['tasks_id'] = tasks_id

        serializer = IssueObjectDetailSerializer(data=params)
        serializer.is_valid(raise_exception=True)
        detail = serializer.build_detail(company)
        if detail is None:
            return Response({"error": "Issues not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(detail)


class IssueDetailAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, issue_id):
        company = request.user.companies.first()
        try:
            issue = ImportIssue.objects.get(id=issue_id, task__company=company)
        except ImportIssue.DoesNotExist:
            return Response({"error": "Issue not found."}, status=status.HTTP_404_NOT_FOUND)

        serializer = ImportIssueSerializer(issue)
        return Response(serializer.data)



class IssueResolveAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        company = request.user.companies.first()
        serializer = ResolveIssueSerializer(data=request.data, context={'company': company})
        if serializer.is_valid():
            result = serializer.save()
            return Response(result, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
