from django.urls import path

from .views import (
    IssueDetailAPIView,
    IssueObjectDetailAPIView,
    IssueResolveAPIView,
    SalesDataUploadView,
    StoreDataUploadView,
    TaskIssuesAPIView,
    check_task_status,
)

urlpatterns = [
    path('upload-store-data/', StoreDataUploadView.as_view(), name='store-data-upload'),              # POST: завантаження CSV каталогу товарів
    path('upload-sales-data/', SalesDataUploadView.as_view(), name='sales-data-upload'),              # POST: завантаження CSV історії продажів
    path('check-status/<str:task_id>/', check_task_status, name='check-task-status'),                 # GET: статус і прогрес Celery-задачі імпорту
    path('task-issues/', TaskIssuesAPIView.as_view(), name='task-issues'),                            # GET: згрупований список проблем імпорту з фільтрами
    path('task-issues/object/', IssueObjectDetailAPIView.as_view(), name='task-issues-object-detail'),  # GET: деталі конфлікту конкретного об'єкта (БД + CSV)
    path('task-issues/resolve/', IssueResolveAPIView.as_view(), name='task-issues-resolve'),          # POST: атомарне вирішення проблем імпорту
    path('task-issues/<int:issue_id>/', IssueDetailAPIView.as_view(), name='task-issues-detail'),     # GET: сирі деталі окремого запису ImportIssue
]
