from django.contrib import admin

from .models import ImportIssue, ImportTask


@admin.register(ImportTask)
class ImportTaskAdmin(admin.ModelAdmin):
    list_display = ('id', 'task_id', 'company', 'store', 'file_name', 'status', 'total_rows', 'created')
    list_filter = ('status', 'company')
    search_fields = ('task_id', 'file_name')


@admin.register(ImportIssue)
class ImportIssueAdmin(admin.ModelAdmin):
    list_display = ('id', 'task', 'type', 'object_id', 'row_number', 'created')
    list_filter = ('type',)
    search_fields = ('object_id', 'task__task_id')
