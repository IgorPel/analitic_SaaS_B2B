import uuid

from django.contrib.auth.models import User
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django_extensions.db.models import TimeStampedModel


def get_default_dashboard_preferences():
    """Повертає 3 стандартні віджети дашборду з унікальними UUID для нової компанії.

    Включає: динаміку виторгу (revenue Line), LTV (Bar із unique_dates і group_and_limit)
    та топ категорій (top_categories Pie).
    """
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
            "para": {
                "date_range": "latest_30_days",
                "limits": 5
            },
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
    """Компанія-тенант: верхній рівень ізоляції даних користувача (містить created/modified)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)      # Унікальний UUID компанії
    name = models.CharField(max_length=100)                                          # Назва компанії
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name="companies")  # Користувач-власник компанії
    dashboard_preferences = models.JSONField(                                        # JSON-масив конфігурацій віджетів дашборду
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
    """Магазин, що належить певній компанії та групує товари й замовлення."""

    id = models.UUIDField(                                                           # Унікальний UUID магазину
        primary_key=True,
        default=uuid.uuid4,
        editable=False
    )
    company = models.ForeignKey(Company, related_name="stores", on_delete=models.CASCADE)  # Компанія-власник магазину
    name = models.CharField(max_length=100)                                          # Назва магазину
    currency = models.CharField(max_length=3, default='USD')                         # ISO-код валюти магазину

    class Meta:
        verbose_name = _('Store')
        verbose_name_plural = _('Stores')

    def __str__(self):
        return self.name


class Category(models.Model):
    """Ієрархічне дерево категорій товарів у межах компанії (вкладеність через parent)."""

    name = models.CharField(max_length=100)                                          # Назва категорії
    parent = models.ForeignKey(                                                      # Батьківська категорія (None для кореневої)
        'self',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='children'
    )
    company = models.ForeignKey(Company, related_name="categories", on_delete=models.CASCADE)  # Компанія, якій належить дерево категорій

    class Meta:
        verbose_name = _('Category')
        verbose_name_plural = _('Categories')

    def __str__(self):
        return self.name


class Product(models.Model):
    """Товар каталогу (SKU) у межах магазину з підтримкою кількох категорій (M2M)."""

    name = models.CharField(max_length=100)                                          # Назва товару
    sku = models.CharField(max_length=100, db_index=True)                            # Артикул товару (індексований для швидкого пошуку при імпорті)
    category = models.ManyToManyField(Category, related_name="products")             # Категорії, до яких відноситься товар
    store = models.ForeignKey(Store, related_name="products", on_delete=models.CASCADE)  # Магазин, у якому продається товар
    current_price = models.DecimalField(max_digits=12, decimal_places=2)             # Поточна ціна товару

    class Meta:
        verbose_name = _('Product')
        verbose_name_plural = _('Products')

    def __str__(self):
        return self.name


class Customer(TimeStampedModel):
    """Кінцевий покупець, ізольований у межах компанії (містить created/modified)."""

    email = models.EmailField()                                                      # Email-адреса клієнта
    company = models.ForeignKey(Company, related_name="customers", on_delete=models.CASCADE)  # Компанія, у якій зроблені замовлення

    class Meta:
        verbose_name = _('Customer')
        verbose_name_plural = _('Customers')

    def __str__(self):
        return self.email


class OrderQuerySet(models.QuerySet):
    """Кастомний QuerySet для замовлень із фільтрацією за періодом."""

    def within_dates(self, start_date=None, end_date=None):
        """Фільтрує замовлення за order_date; якщо end_date не вказано, бере поточний час (timezone.now())."""
        if end_date is None:
            end_date = timezone.now()

        qs = self.filter(order_date__lte=end_date)

        if start_date is not None:
            qs = qs.filter(order_date__gte=start_date)

        return qs


class Order(TimeStampedModel):
    """Замовлення магазину з унікальністю (store, order_id) і менеджером OrderQuerySet."""

    order_id = models.CharField(max_length=255, db_index=True)                       # Зовнішній ідентифікатор замовлення (унікальний у межах магазину)
    customer = models.ForeignKey(Customer, related_name="orders", on_delete=models.CASCADE)  # Покупець, який оформив замовлення
    store = models.ForeignKey(Store, related_name="orders", on_delete=models.CASCADE)        # Магазин, у якому здійснено замовлення
    total_price = models.DecimalField(max_digits=12, decimal_places=2)               # Загальна сума замовлення
    order_date = models.DateTimeField()                                              # Дата та час оформлення замовлення

    class Status(models.TextChoices):
        """Допустимі статуси замовлення."""

        COMPLETED = 'CM', _('Completed')                                             # Завершене замовлення
        CANCELED = 'CN', _("Canceled")                                               # Скасоване замовлення
        RETURNED = 'RT', _("Returned")                                               # Повернене замовлення

    status = models.CharField(                                                       # Поточний статус замовлення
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
    """Кастомний QuerySet для позицій замовлень із фільтрацією за датою замовлення."""

    def within_dates(self, start_date=None, end_date=None):
        """Фільтрує позиції за order__order_date; якщо end_date не вказано, бере поточний час (timezone.now())."""
        if end_date is None:
            end_date = timezone.now()

        qs = self.filter(order__order_date__lte=end_date)

        if start_date is not None:
            qs = qs.filter(order__order_date__gte=start_date)

        return qs


class OrderItem(models.Model):
    """Позиція замовлення; захищає пов'язаний товар від видалення через on_delete=PROTECT."""

    product = models.ForeignKey(Product, related_name="order_items", on_delete=models.PROTECT)  # Товар позиції (заборонено видаляти при наявних продажах)
    order = models.ForeignKey(Order, related_name="items", on_delete=models.CASCADE)            # Батьківське замовлення
    quantity = models.PositiveIntegerField()                                                    # Кількість проданих одиниць
    price_at_purchase = models.DecimalField(max_digits=12, decimal_places=2)                    # Ціна за одиницю на момент покупки

    objects = OrderItemQuerySet.as_manager()

    def __str__(self):
        return f'{self.order.order_id} - {self.product.name}'
