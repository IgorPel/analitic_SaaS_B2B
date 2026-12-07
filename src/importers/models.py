from django.db import models
from django.utils.translation import gettext_lazy as _
from django_extensions.db.models import TimeStampedModel

from src.analytics.models import Company, Store


class ImportTask(TimeStampedModel):
    company = models.ForeignKey(Company, related_name="import_tasks", on_delete=models.CASCADE)
    store = models.ForeignKey(Store, related_name="import_tasks", on_delete=models.CASCADE)
    task_id = models.CharField(max_length=255, unique=True)
    total_rows = models.PositiveIntegerField(null=True, blank=True)
    file_name = models.CharField(max_length=255, blank=True)
    class Status(models.TextChoices):
        PROCESSING = 'PR', _('Processing')
        SUCCESS = 'SU', _("Success")
        COMPLETED_WITH_WARNINGS = 'RT', _("Completed with Warnings")
        FAILED = 'FA', _("Failed")

    status = models.CharField(
        max_length=2,
        choices=Status.choices,
        default=Status.PROCESSING
    )
    class Meta:
        verbose_name = _('ImportTask')
        verbose_name_plural = _('ImportTasks')

    def __str__(self):
        return f"""[{self.status}] {self.company.name} - Task: {self.task_id}"""

    def __repr__(self):
        return f"Task: [{self.task_id}] Company: [{self.company.name}]\nRow: {self.total_rows}\n"

class ImportIssue(TimeStampedModel):
    task = models.ForeignKey(ImportTask, related_name="import_issues", on_delete=models.CASCADE)
    type = models.CharField(max_length=50)
    object_id = models.CharField(max_length=255, blank=True)
    row_number = models.PositiveIntegerField(null=True, blank=True)
    raw_data = models.JSONField(null=True, blank=True)

    class Meta:
        verbose_name = _('ImportIssue')
        verbose_name_plural = _('ImportIssues')

    def __str__(self):
        return f"Line: {self.row_number} type: [{self.type}]\nDescription:\n{self.__description()}"

    def __description(self):
        match self.type:
            case 'CUSTOMER_MISMATCH':
                return f'Order {self.object_id} have more than one customer email.'
            case 'STATUS_MISMATCH':
                return f'Order {self.object_id} have different status.'
            case 'DATE_MISMATCH':
                return f'Order {self.object_id} have different date.'
            case 'MISSING_SKU':
                return f'SKU \'{self.object_id}\' created as draft.'
            case _:
                return f'Issue {self.type} for {self.object_id}.'

    def __repr__(self):
        return f"Task: [{self.task.task_id}] Company: [{self.task.company.name}]\nRow: {self.row_number}\nType: {self.type}\nDescription: {self.__description()}\nRaw Data: {self.raw_data}\n"

