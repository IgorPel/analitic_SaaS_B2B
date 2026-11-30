import uuid

from django.contrib.auth.models import User
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django_extensions.db.models import TimeStampedModel


def get_default_dashboard_preferences():
    return [
        {
            "id": str(uuid.uuid4()),
            "func": "revenue",
            "para": {"date_range": "latest_30_days"},
            "chart": {
                'type': "Line",
                'x_axis': "date",
                'y_axis': "revenue"
            },
            "stores": []
        },
        {
            "id": str(uuid.uuid4()),
            "func": "ltv",
            "para": {
                "date_range": "latest_7_days",
                "unique_dates": True,
                "group_and_limit": {
                    'group_by': {
                        'customer': 'F',
                        'total_price': 'SUM'
                    },
                    'limit': 5,
                    'order_by': ['-total_price']
                }
            },
            "chart": {
                "per": {
                    "revenue": {
                        "radius": [4, 4, 0, 0],
                        "barSize": 35,
                        "xAxisId": True,
                        "nameSuffix": "Revenue",
                        "fillOpacity": 1
                    },
                    "cm_revenue": {
                        "radius": [4, 4, 0, 0],
                        "barSize": 35,
                        "xAxisId": True,
                        "nameSuffix": "CM Revenue",
                        "fillOpacity": 0.25
                    }
                },
                "type": "Bar",
            "x_axis": {
                "x_axis": "date",
                "x_axidx": {
                "revenue": {
                    "stroke": "#64748b",
                    "orientation": "bottom"
                },
                "cm_revenue": {}
                }
            },
            "y_axis": "revenue",
            "multiple": True
            },
            "stores": []
        },
        {
            "id": str(uuid.uuid4()),
            "func": "top_categories",
            "para": {"date_range": "latest_30_days",
                     "limits": 5},
            "chart": {
                'type': "Pie",
                "x_axis": {
                    "x_axis": "category_name"
                },
                'y_axis': "sales"
            },
            "stores": []
        }
    ]

class Company(TimeStampedModel):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=100)
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name="companies")
    dashboard_preferences = models.JSONField(
        default=get_default_dashboard_preferences,
        blank=True,
        help_text="Зберігає конфігурацію віджетів для фронтенду"
    )
    class Meta:
        verbose_name = _('Company')
        verbose_name_plural = _('Companies')

    def __str__(self):
        return self.name


class Store(models.Model):
    id = models.UUIDField(primary_key=True,
                          default=uuid.uuid4,
                          editable=False)
    company = models.ForeignKey(Company, related_name="stores", on_delete=models.CASCADE)
    name = models.CharField(max_length=100)
    currency = models.CharField(max_length=3, default='USD')
    class Meta:
        verbose_name = _('Store')
        verbose_name_plural = _('Stores')

    def __str__(self):
        return self.name


class Category(models.Model):
    name = models.CharField(max_length=100)
    parent = models.ForeignKey('self',
                               on_delete=models.CASCADE,
                               null=True,
                               blank=True,
                               related_name='children')

    company = models.ForeignKey(Company, related_name="categories", on_delete=models.CASCADE)

    def __str__(self):
        return self.name

    class Meta:
        verbose_name = _('Category')
        verbose_name_plural = _('Categories')

class Product(models.Model):
    name = models.CharField(max_length=100)
    sku = models.CharField(max_length=100, db_index=True)
    category = models.ManyToManyField(Category, related_name="products")
    store = models.ForeignKey(Store, related_name="products", on_delete=models.CASCADE)
    current_price = models.DecimalField(max_digits=12, decimal_places=2)
    class Meta:
        verbose_name = _('Product')
        verbose_name_plural = _('Products')

    def __str__(self):
        return self.name


class Customer(TimeStampedModel):
    email = models.EmailField()
    company = models.ForeignKey(Company, related_name="customers", on_delete=models.CASCADE)
    class Meta:
        verbose_name = _('Customer')
        verbose_name_plural = _('Customers')

    def __str__(self):
        return self.email


class OrderQuerySet(models.QuerySet):
    def within_dates(self, start_date=None, end_date=None):
        if end_date is None:
            end_date = timezone.now()

        qs = self.filter(order_date__lte=end_date)

        if start_date is not None:
            qs = qs.filter(order_date__gte=start_date)

        return qs

class Order(TimeStampedModel):
    order_id = models.CharField(max_length=255, db_index=True)
    customer = models.ForeignKey(Customer, related_name="orders", on_delete=models.CASCADE)
    store = models.ForeignKey(Store, related_name="orders", on_delete=models.CASCADE)
    total_price = models.DecimalField(max_digits=12, decimal_places=2)
    order_date = models.DateTimeField()
    class Status(models.TextChoices):
        COMPLETED = 'CM', _('Completed')
        CANCELED = 'CN', _("Canceled")
        RETURNED = 'RT', _("Returned")

    status = models.CharField(
        max_length=2,
        choices=Status.choices,
        default=Status.COMPLETED
    )

    class Meta:
        verbose_name = _('Order')
        verbose_name_plural = _('Orders')
        constraints = [
            models.UniqueConstraint(
                fields=['store', 'order_id'],
                name='unique_order_per_store'
            )
        ]

    def __str__(self):
        return self.order_id

    objects = OrderQuerySet.as_manager()

class OrderItemQuerySet(models.QuerySet):
    def within_dates(self, start_date=None, end_date=None):
        if end_date is None:
            end_date = timezone.now()

        qs = self.filter(order__order_date__lte=end_date)

        if start_date is not None:
            qs = qs.filter(order__order_date__gte=start_date)

        return qs


class OrderItem(models.Model):

    product = models.ForeignKey(Product, related_name="order_items", on_delete=models.PROTECT)
    order = models.ForeignKey(Order, related_name="items", on_delete=models.CASCADE)
    quantity = models.PositiveIntegerField()
    price_at_purchase = models.DecimalField(max_digits=12, decimal_places=2)

    def __str__(self):
        return f'{self.order.order_id} - {self.product.name}'

    objects = OrderItemQuerySet.as_manager()
class PriceHistory(models.Model):
    product = models.ForeignKey(Product, related_name="price_history", on_delete=models.CASCADE)
    price = models.DecimalField(max_digits=12, decimal_places=2)
    changed_at = models.DateTimeField(auto_now=None)
    class Meta:
        verbose_name = _('PriceHistory')
        verbose_name_plural = _('PriceHistory')

    def __str__(self):
        return f'{self.product.name} - {self.price}'

class ImportTask(TimeStampedModel):
    company = models.ForeignKey(Company, related_name="import_tasks", on_delete=models.CASCADE)
    store = models.ForeignKey(Store, related_name="import_tasks", on_delete=models.CASCADE)
    task_id = models.CharField(max_length=255, db_index=True)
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
        

    def __repr__(self):
        return f"Task: [{self.task.task_id}] Company: [{self.task.company.name}]\nRow: {self.row_number}\nType: {self.type}\nDescription: {self.__description()}\nRaw Data: {self.raw_data}\n"

