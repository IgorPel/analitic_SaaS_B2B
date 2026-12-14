import uuid

import django.db.models.deletion
import django_extensions.db.fields
from django.conf import settings
from django.db import migrations, models

import src.business.models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ('analytics', '0010_alter_models_table_for_business'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[],
            state_operations=[
                migrations.CreateModel(
                    name='Company',
                    fields=[
                        ('created', django_extensions.db.fields.CreationDateTimeField(auto_now_add=True, verbose_name='created')),
                        ('modified', django_extensions.db.fields.ModificationDateTimeField(auto_now=True, verbose_name='modified')),
                        ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                        ('name', models.CharField(max_length=100)),
                        ('dashboard_preferences', models.JSONField(blank=True, default=src.business.models.get_default_dashboard_preferences, help_text='Зберігає конфігурацію віджетів для фронтенду')),
                        ('owner', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='companies', to=settings.AUTH_USER_MODEL)),
                    ],
                    options={
                        'verbose_name': 'Company',
                        'verbose_name_plural': 'Companies',
                    },
                ),
                migrations.CreateModel(
                    name='Store',
                    fields=[
                        ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                        ('name', models.CharField(max_length=100)),
                        ('currency', models.CharField(default='USD', max_length=3)),
                        ('company', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='stores', to='business.company')),
                    ],
                    options={
                        'verbose_name': 'Store',
                        'verbose_name_plural': 'Stores',
                    },
                ),
                migrations.CreateModel(
                    name='Category',
                    fields=[
                        ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                        ('name', models.CharField(max_length=100)),
                        ('company', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='categories', to='business.company')),
                        ('parent', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='children', to='business.category')),
                    ],
                    options={
                        'verbose_name': 'Category',
                        'verbose_name_plural': 'Categories',
                    },
                ),
                migrations.CreateModel(
                    name='Product',
                    fields=[
                        ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                        ('name', models.CharField(max_length=100)),
                        ('sku', models.CharField(db_index=True, max_length=100)),
                        ('current_price', models.DecimalField(decimal_places=2, max_digits=12)),
                        ('category', models.ManyToManyField(related_name='products', to='business.category')),
                        ('store', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='products', to='business.store')),
                    ],
                    options={
                        'verbose_name': 'Product',
                        'verbose_name_plural': 'Products',
                    },
                ),
                migrations.CreateModel(
                    name='Customer',
                    fields=[
                        ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                        ('created', django_extensions.db.fields.CreationDateTimeField(auto_now_add=True, verbose_name='created')),
                        ('modified', django_extensions.db.fields.ModificationDateTimeField(auto_now=True, verbose_name='modified')),
                        ('email', models.EmailField(max_length=254)),
                        ('company', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='customers', to='business.company')),
                    ],
                    options={
                        'verbose_name': 'Customer',
                        'verbose_name_plural': 'Customers',
                    },
                ),
                migrations.CreateModel(
                    name='Order',
                    fields=[
                        ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                        ('created', django_extensions.db.fields.CreationDateTimeField(auto_now_add=True, verbose_name='created')),
                        ('modified', django_extensions.db.fields.ModificationDateTimeField(auto_now=True, verbose_name='modified')),
                        ('order_id', models.CharField(db_index=True, max_length=255)),
                        ('total_price', models.DecimalField(decimal_places=2, max_digits=12)),
                        ('order_date', models.DateTimeField()),
                        ('status', models.CharField(choices=[('CM', 'Completed'), ('CN', 'Canceled'), ('RT', 'Returned')], default='CM', max_length=2)),
                        ('customer', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='orders', to='business.customer')),
                        ('store', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='orders', to='business.store')),
                    ],
                    options={
                        'verbose_name': 'Order',
                        'verbose_name_plural': 'Orders',
                    },
                ),
                migrations.CreateModel(
                    name='OrderItem',
                    fields=[
                        ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                        ('quantity', models.PositiveIntegerField()),
                        ('price_at_purchase', models.DecimalField(decimal_places=2, max_digits=12)),
                        ('order', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='items', to='business.order')),
                        ('product', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='order_items', to='business.product')),
                    ],
                ),
                migrations.AddConstraint(
                    model_name='order',
                    constraint=models.UniqueConstraint(fields=('store', 'order_id'), name='unique_order_per_store'),
                ),
            ],
        ),
    ]
