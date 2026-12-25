import os
import uuid

from celery.result import AsyncResult
from django.conf import settings
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from src.business.models import Store

from .models import ImportIssue, ImportTask
from .serializers import (
    FileUploadSerializer,
    ImportIssueSerializer,
    IssueObjectDetailSerializer,
    IssuesSerializer,
    ResolveIssueSerializer,
)
from .tasks import process_sales_data, process_warehouse_data


class SalesDataUploadView(APIView):
    """POST /importers/upload-sales-data/ — завантаження CSV історії продажів для асинхронної обробки."""

    parser_classes = (MultiPartParser, FormParser)
    permission_classes = [IsAuthenticated]

    def post(self, request, *args, **kwargs):
        """Приймає multipart/form-data (file: .csv, store_name), створює ImportTask і запускає process_sales_data.

        Відповіді: 202 Accepted із {"message", "task_id"}; 400 при помилках валідації; 403 без компанії.
        """
        serializer = FileUploadSerializer(data=request.data)
        if serializer.is_valid():
            company = request.user.companies.first()
            if not company:
                return Response(
                    {"error": "Company not found for the current user."},
                    status=status.HTTP_403_FORBIDDEN,
                )

            file_obj = serializer.validated_data['file']
            store_name = serializer.validated_data['store_name']
            store, _ = Store.objects.get_or_create(name=store_name, company=company)

            # Зберігаємо тимчасовий CSV-файл на диск із UUID-префіксом для передачі у Celery-воркер
            file_name = f"{uuid.uuid4()}_{file_obj.name}"
            file_path = os.path.join(settings.MEDIA_ROOT, 'uploads', file_name)

            os.makedirs(os.path.dirname(file_path), exist_ok=True)

            with open(file_path, 'wb+') as destination:
                for chunk in file_obj.chunks():
                    destination.write(chunk)

            # Створюємо ImportTask до відправки задачі в чергу, щоб уникнути race condition із воркером
            task_id = str(uuid.uuid4())
            ImportTask.objects.create(
                task_id=task_id,
                company=company,
                store=store,
                file_name=file_obj.name,
            )
            process_sales_data.apply_async(
                args=(file_path, str(company.id), str(store.id)),
                kwargs={'origin_file_name': file_obj.name},
                task_id=task_id,
            )

            return Response({
                "message": "File uploaded successfully. Processing started.",
                "task_id": task_id
            }, status=status.HTTP_202_ACCEPTED)

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class StoreDataUploadView(APIView):
    """POST /importers/upload-store-data/ — завантаження CSV каталогу товарів для асинхронної обробки."""

    parser_classes = (MultiPartParser, FormParser)
    permission_classes = [IsAuthenticated]

    def post(self, request, *args, **kwargs):
        """Приймає multipart/form-data (file: .csv, store_name), створює ImportTask і запускає process_warehouse_data.

        Відповіді: 202 Accepted із {"message", "task_id"}; 400 при помилках валідації; 403 без компанії.
        """
        serializer = FileUploadSerializer(data=request.data)
        if serializer.is_valid():
            company = request.user.companies.first()
            if not company:
                return Response(
                    {"error": "Company not found for the current user."},
                    status=status.HTTP_403_FORBIDDEN,
                )

            file_obj = serializer.validated_data['file']
            store_name = serializer.validated_data['store_name']

            store, _ = Store.objects.get_or_create(name=store_name, company=company)

            # Зберігаємо тимчасовий CSV-файл на диск із UUID-префіксом для передачі у Celery-воркер
            file_name = f"{uuid.uuid4()}_{file_obj.name}"
            file_path = os.path.join(settings.MEDIA_ROOT, 'uploads', file_name)

            os.makedirs(os.path.dirname(file_path), exist_ok=True)

            with open(file_path, 'wb+') as destination:
                for chunk in file_obj.chunks():
                    destination.write(chunk)

            # Створюємо ImportTask до відправки задачі в чергу, щоб уникнути race condition із воркером
            task_id = str(uuid.uuid4())
            ImportTask.objects.create(
                task_id=task_id,
                company=company,
                store=store,
                file_name=file_obj.name,
            )
            process_warehouse_data.apply_async(
                args=(file_path, str(store.id), str(company.id)),
                kwargs={'origin_file_name': file_obj.name},
                task_id=task_id,
            )

            return Response({
                "message": "File uploaded successfully. Processing started.",
                "task_id": task_id
            }, status=status.HTTP_202_ACCEPTED)

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def check_task_status(request, task_id):
    """GET /importers/check-status/<task_id>/ — статус і результат Celery-задачі імпорту.

    Перевіряє належність задачі компанії поточного користувача (захист від IDOR).
    Відповіді: 200 OK із {"task_id", "status", "result"}; 403 без компанії; 404 якщо задачу не знайдено.
    """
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


class TaskIssuesAPIView(APIView):
    """GET /importers/task-issues/ — згрупований за об'єктами список розбіжностей імпорту компанії."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        """Приймає query-параметри: tasks_id[], search, entity_type ('ORDER'|'PRODUCT'), issue_type, page, page_size.

        Повертає лічильники, метадані фільтрів і поточну сторінку згрупованих конфліктів (200 OK).
        """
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
    """GET /importers/task-issues/object/ — детальна форма розв'язання конфліктів для конкретного об'єкта."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        """Приймає query-параметри entity_type, store_id, object_id та необов'язковий tasks_id[].

        Повертає поточні значення з БД, варіанти з CSV і метадані полів для редагування (200 OK) або 404.
        """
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
    """GET /importers/task-issues/<issue_id>/ — перегляд окремого запису ImportIssue."""

    permission_classes = [IsAuthenticated]

    def get(self, request, issue_id):
        """Повертає серіалізовані сирі дані помилки імпорту в межах компанії користувача (200 OK) або 404."""
        company = request.user.companies.first()
        try:
            issue = ImportIssue.objects.get(id=issue_id, task__company=company)
        except ImportIssue.DoesNotExist:
            return Response({"error": "Issue not found."}, status=status.HTTP_404_NOT_FOUND)

        serializer = ImportIssueSerializer(issue)
        return Response(serializer.data)


class IssueResolveAPIView(APIView):
    """POST /importers/task-issues/resolve/ — атомарне вирішення розбіжностей імпорту."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        """Приймає JSON (issue_ids[], entity_type, object_id, store_id, необов'язково resolved_data).

        Оновлює сутність у БД, видаляє вирішені ImportIssue, оновлює статус ImportTask та інвалідує кеш компанії.
        Відповіді: 201 Created із підсумком; 400 при помилках валідації; 403 без компанії.
        """
        company = request.user.companies.first()
        if not company:
            return Response(
                {"error": "Company not found for the current user."},
                status=status.HTTP_403_FORBIDDEN,
            )
        serializer = ResolveIssueSerializer(data=request.data, context={'company': company})
        if serializer.is_valid():
            result = serializer.save()
            return Response(result, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
