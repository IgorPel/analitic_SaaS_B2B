from django.urls import path

from .views import (
    IssueDetailAPIView,
    IssueObjectDetailAPIView,
    IssueResolveAPIView,
    SalesDataUploadView,
    StoreDataUploadView,
    TaskIssuesAPIView,
    check_task_status
)

urlpatterns = [
    path('upload-store-data/', StoreDataUploadView.as_view(), name='store-data-upload'),
    path('upload-sales-data/', SalesDataUploadView.as_view(), name='sales-data-upload'),
    path('check-status/<str:task_id>/', check_task_status, name='check-task-status'),
    path('task-issues/', TaskIssuesAPIView.as_view(), name='task-issues'),
    path('task-issues/object/', IssueObjectDetailAPIView.as_view(), name='task-issues-object-detail'),
    path('task-issues/resolve/', IssueResolveAPIView.as_view(), name='task-issues-resolve'),
    path('task-issues/<int:issue_id>/', IssueDetailAPIView.as_view(), name='task-issues-detail'),
]  
