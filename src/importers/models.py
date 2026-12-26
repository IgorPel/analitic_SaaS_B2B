from django.db import models
from django.utils.translation import gettext_lazy as _
from django_extensions.db.models import TimeStampedModel

from src.business.models import Company, Store


class ImportTask(TimeStampedModel):
    """Запис однієї фонової Celery-задачі імпорту CSV у межах компанії та магазину."""

    company = models.ForeignKey(Company, related_name="import_tasks", on_delete=models.CASCADE)  # Компанія-власник імпорту
    store = models.ForeignKey(Store, related_name="import_tasks", on_delete=models.CASCADE)      # Цільовий магазин імпорту
    task_id = models.CharField(max_length=255, unique=True)                                      # Унікальний ID задачі Celery (створюється до apply_async)
    total_rows = models.PositiveIntegerField(null=True, blank=True)                              # Загальна кількість рядків даних у CSV (без заголовка)
    file_name = models.CharField(max_length=255, blank=True)                                     # Оригінальна назва завантаженого файлу

    class Status(models.TextChoices):
        """Життєвий цикл задачі імпорту."""

        PROCESSING = 'PR', _('Processing')                                                       # Задача виконується
        SUCCESS = 'SU', _("Success")                                                             # Успішно завершено без проблем (або всі розбіжності вирішено)
        COMPLETED_WITH_WARNINGS = 'RT', _("Completed with Warnings")                             # Завершено з виявленими ImportIssue
        FAILED = 'FA', _("Failed")                                                               # Завершено з помилкою або порожній файл

    status = models.CharField(                                                                   # Поточний статус задачі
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
    """Окрема розбіжність або товар-чернетка, зафіксовані під час парсингу рядка CSV."""

    task = models.ForeignKey(ImportTask, related_name="import_issues", on_delete=models.CASCADE)  # Задача імпорту, у якій знайдено проблему
    type = models.CharField(max_length=50)                                                        # Код типу проблеми (CUSTOMER_MISMATCH, STATUS_MISMATCH, DATE_MISMATCH, MISSING_SKU)
    object_id = models.CharField(max_length=255, blank=True)                                      # Ідентифікатор сутності з файлу (order_id або sku)
    row_number = models.PositiveIntegerField(null=True, blank=True)                               # Номер рядка у CSV-файлі
    raw_data = models.JSONField(null=True, blank=True)                                            # Сирий рядок CSV для порівняння при вирішенні конфлікту

    class Meta:
        verbose_name = _('ImportIssue')
        verbose_name_plural = _('ImportIssues')

    def __str__(self):
        return f"Line: {self.row_number} type: [{self.type}]\nDescription:\n{self.__description()}"

    def __description(self):
        """Формує текстовий опис проблеми за її типом (CUSTOMER_MISMATCH, STATUS_MISMATCH, DATE_MISMATCH, MISSING_SKU)."""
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

