import uuid
from decimal import Decimal

from django.test import TestCase

import csv
import io
import os
from django.urls import reverse
from rest_framework.test import APITestCase
from django.test import override_settings
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from .models import Company, Customer, ImportIssue, ImportTask, Order, OrderItem, Store, Category, Product, PriceHistory
from django.utils import timezone
from datetime import timedelta, time, datetime, timezone
from .analytic_func import *
from .cache_utils import get_company_cache_version
from django.contrib.auth.models import User


import os

def upload_data(self, url, path, store=None, user=None):
    if not store:
        store = self.store

    if user:

        if hasattr(self.client, 'force_authenticate'):
            self.client.force_authenticate(user=user)
        else:
            self.client.force_login(user=user)

    current_dir = os.path.dirname(os.path.abspath(__file__))
    file_path = os.path.join(current_dir, path)

    with open(file_path, 'rb') as csv_file:
        response = self.client.post(url, {
            'file': csv_file,
            'store_name': store.name,
        }, format='multipart')

    if user:

        if hasattr(self.client, 'force_authenticate'):
            self.client.force_authenticate(user=None)
        else:
            self.client.logout()

    return response

@override_settings(CELERY_TASK_ALWAYS_EAGER=True, CELERY_TASK_EAGER_PROPAGATES=True)
class CatalogUploadIntegrationTest(APITestCase):

    def setUp(self):
        test_user = User.objects.create_user("TEST", "test@gmail.com", "testtest")
        self.client.force_authenticate(user=test_user)
        self.company = Company.objects.create(name="Test Company", owner=test_user)
        self.store = Store.objects.create(name="Test Store", company=self.company)
        self.upload_url = reverse('store-data-upload')

    def test_api_upload_creates_categories_and_products(self):
        current_dir = os.path.dirname(os.path.abspath(__file__))
        file_path = os.path.join(current_dir, 'test_data', 'test_upload_catalog.csv')

        with open(file_path, 'rb') as csv_file:
            response = self.client.post(self.upload_url, {
                'file': csv_file,
                'store_name': self.store.name
            }, format='multipart')

        self.assertEqual(response.status_code, 202, response.data)

        self.assertEqual(Category.objects.count(), 4)

        root_category = Category.objects.get(name="Техніка")
        self.assertIsNone(root_category.parent)
        sub_category = Category.objects.get(name="Електроніка")
        self.assertEqual(sub_category.parent, root_category)
        smartphones = Category.objects.get(name="Смартфони")
        self.assertEqual(smartphones.parent, sub_category)
        accessories = Category.objects.get(name="Аксесуари")
        self.assertEqual(accessories.parent, root_category)

        self.assertEqual(Product.objects.count(), 2)

        iphone = Product.objects.get(sku='SKU-1001')
        self.assertEqual(iphone.name, 'iPhone 15')

        self.assertIn(smartphones, iphone.category.all())
        self.assertEqual(iphone.store, self.store)

@override_settings(CELERY_TASK_ALWAYS_EAGER=True, CELERY_TASK_EAGER_PROPAGATES=True)
class SalesUploadIntegrationTest(APITestCase):
    def setUp(self):

        self.test_user = User.objects.create_user("TEST", "test@gmail.com", "testtest")
        self.client.force_authenticate(user=self.test_user)
        self.company = Company.objects.create(name="Test Company", owner=self.test_user)

        self.store = Store.objects.create(name="Test Store", company=self.company)
        self.category = Category.objects.create(name="Test Category", company=self.company)

        self.first_product = Product.objects.create(
            sku='SKU-1001',
            name='iPhone 15',
            store=self.store,
            current_price=Decimal('1000.00')
        )

        self.first_product.category.add(self.category)


        self.second_product = Product.objects.create(
            sku='SKU-1002',
            name='Чохол',
            store=self.store,
            current_price=Decimal('50.00')
        )

        self.second_product.category.add(self.category)


        self.upload_url = reverse('sales-data-upload')

    def test_sales_api_customers(self):
        response = upload_data(self, self.upload_url, 'test_data/test_upload_sales/test_customers.csv', user=self.test_user)
        self.assertEqual(response.status_code, 202)
        self.assertEqual(Customer.objects.count(), 3)
        self.assertTrue(Customer.objects.filter(email='client0@test.com').exists())
        self.assertTrue(Customer.objects.filter(email='client1@test.com').exists())
        self.assertTrue(Customer.objects.filter(email='client2@test.com').exists())


    def test_sales_api_products(self):

        response = upload_data(self, self.upload_url, 'test_data/test_upload_sales/test_product.csv', user=self.test_user)
        self.assertEqual(response.status_code, 202)
        self.assertEqual(Product.objects.count(), 3)
        self.assertEqual(ImportIssue.objects.count(), 1)
        issue = ImportIssue.objects.first()
        self.assertEqual(issue.type, 'MISSING_SKU')
        self.assertEqual(issue.description, 'SKU \'SKU-1003\' created as draft.')
        self.assertEqual(issue.row_number, 4)


    def test_sales_api_orders(self):

        response = upload_data(self, self.upload_url, 'test_data/test_upload_sales/test_orders.csv', user=self.test_user)

        self.assertEqual(response.status_code, 202)
        self.assertEqual(Order.objects.count(), 7)
        self.assertEqual(ImportIssue.objects.count(), 3)
        self.assertEqual(Order.objects.filter(order_id='ORD-002').first().total_price, Decimal(280.00))

        email_issue = ImportIssue.objects.filter(type='CUSTOMER_MISMATCH').first()
        self.assertEqual(email_issue.description, 'Order ORD-001 have more than one customer email.')
        self.assertEqual(email_issue.row_number, 2)

        self.assertEqual(Order.objects.filter(order_id='ORD-003').first().status, Order.Status.COMPLETED)
        self.assertEqual(Order.objects.filter(order_id='ORD-004').first().status, Order.Status.CANCELED)
        self.assertEqual(Order.objects.filter(order_id='ORD-005').first().status, Order.Status.RETURNED)

        time_issue = ImportIssue.objects.filter(type='DATE_MISMATCH').first()
        self.assertEqual(time_issue.description, 'Order ORD-006 have different date.')
        self.assertEqual(time_issue.row_number, 10)

        status_issue = ImportIssue.objects.filter(type='STATUS_MISMATCH').first()
        self.assertEqual(status_issue.description, 'Order ORD-007 have different status.')
        self.assertEqual(status_issue.row_number, 12)


class AnalyticsFuncTest(APITestCase):

    def setUp(self):
        self.test_user = User.objects.create_user("TEST", "test@gmail.com", "testtest")

        self.company = Company.objects.create(name="TestCompany", owner=self.test_user)
        self.store = Store.objects.create(company=self.company, name="TestStore0")
        self.upload_url_catalog = reverse('store-data-upload')
        self.upload_url_sales = reverse('sales-data-upload')


    def est_formulating_revenue(self):
        response = upload_data(self, self.upload_url_catalog, 'test_data/test_analytics/catalogs/catalog_revenue.csv', user=self.test_user)
        self.assertEqual(response.status_code, 202)

        response = upload_data(self, self.upload_url_sales, 'test_data/test_analytics/func/test_revenue.csv', user=self.test_user)
        self.assertEqual(response.status_code, 202)

        rev = Revenue(stores_id=[self.store.id])
        rev.func()

        result = rev.formulating()


    def est_formulating_ltv(self):
        response = upload_data(self, self.upload_url_catalog, 'test_data/test_analytics/catalogs/catalog_ltv.csv', user=self.test_user)
        self.assertEqual(response.status_code, 202)


        response = upload_data(self, self.upload_url_sales, 'test_data/test_analytics/func/test_ltv.csv', user=self.test_user)
        self.assertEqual(response.status_code, 202)

        rev = LTV(stores_id=[self.store.id])
        rev.func()

        result = rev.formulating()


    def est_revenue(self):

        response = upload_data(self, self.upload_url_catalog, 'test_data/test_analytics/catalogs/catalog_revenue.csv', user=self.test_user)
        self.assertEqual(response.status_code, 202)


        response = upload_data(self, self.upload_url_sales, 'test_data/test_analytics/func/test_revenue.csv', user=self.test_user)
        self.assertEqual(response.status_code, 202)

        rev = Revenue(stores_id=[self.store.id])
        result = rev.func()


        self.assertEqual(result.count(), 7)
        self.assertEqual(result.get(days=datetime(2026,7,13, tzinfo=timezone.utc)).get('revenue'), Decimal('300'))
        self.assertEqual(result.get(days=datetime(2026,7,14, tzinfo=timezone.utc)).get('revenue'), Decimal('200'))
        self.assertEqual(result.get(days=datetime(2026,7,15, tzinfo=timezone.utc)).get('revenue'), Decimal('100'))
        self.assertNotIn(datetime(2026,7,16, tzinfo=timezone.utc), result)
        self.assertNotIn(datetime(2026,7,17, tzinfo=timezone.utc), result)
        self.assertEqual(result.get(days=datetime(2026,7,18, tzinfo=timezone.utc)).get('revenue'), Decimal('200'))
        self.assertEqual(result.get(days=datetime(2026,7,19, tzinfo=timezone.utc)).get('revenue'), Decimal('300'))
        self.assertEqual(result.get(days=datetime(2026,7,20, tzinfo=timezone.utc)).get('revenue'), Decimal('300'))
        self.assertEqual(result.get(days=datetime(2026,7,21, tzinfo=timezone.utc)).get('revenue'), Decimal('600'))


    def test_fill_gaps(self):
        response = upload_data(self, self.upload_url_catalog, 'test_data/test_analytics/catalogs/products.csv', user=self.test_user)
        self.assertEqual(response.status_code, 202)

        response = upload_data(self, self.upload_url_sales, 'test_data/sales_data.csv', user=self.test_user)
        self.assertEqual(response.status_code, 202)

        ltv = LTV(stores_id=[self.store.id], start_date=datetime(2026, 7, 1, tzinfo=timezone.utc), end_date=datetime(2026, 7, 8, tzinfo=timezone.utc),
                  group_and_limit={
                      'group_by': {
                          'customer': 'F',
                          'total_price': 'Sum'
                          },
                    'limit': 5,
                    'order_by': ['-total_price_sum']
                    },
                  fill_blank={
                      'method': 'AtoZ',
                      'start': '2026-07-01',
                      'end': '2026-07-08',
                      'delta': {
                              'func': 'timedelta',
                              'per': 'days',
                              'value': 1
                          },
                      'data_type': 'date', 'key': 'days', 'uniques': 'customer',
                      'to_fill': {
                              'total_prices': ['DefaultValue', 0.0],
                              'cumulative_revenue': ['DefaultValueLeft', 0.0]
                       }
                    },
                    unique_dates=True
        )

        result = ltv.func()
        res = ltv.formulating()

    def est_ltv(self):

        response = upload_data(self, self.upload_url_catalog, 'test_data/test_analytics/catalogs/catalog_ltv.csv', user=self.test_user)
        self.assertEqual(response.status_code, 202)

        response = upload_data(self, self.upload_url_sales, 'test_data/test_analytics/func/test_ltv.csv', user=self.test_user)
        self.assertEqual(response.status_code, 202)

        ltv = LTV(stores_id=[self.store.id])
        result = ltv.func()


        self.assertEqual(result.count(), 13)
        customer = result.filter(customer=Customer.objects.get(email='customer0@test.com'))
        self.assertEqual(customer.count(), 3)
        revenues = [cust['cumulative_revenue'] for cust in customer]
        self.assertEqual(revenues[0], Decimal('100'))
        self.assertEqual(revenues[1], Decimal('200'))
        self.assertEqual(revenues[2], Decimal('300'))


        customer = result.filter(customer=Customer.objects.get(email='customer1@test.com'))
        self.assertEqual(customer.count(), 3)
        revenues = [cust['cumulative_revenue'] for cust in customer]
        self.assertEqual(revenues[0], Decimal('100'))
        self.assertEqual(revenues[1], Decimal('300'))
        self.assertEqual(revenues[2], Decimal('600'))

        customer = result.filter(customer=Customer.objects.get(email='customer2@test.com'))
        self.assertEqual(customer.count(), 2)
        revenues = [cust['cumulative_revenue'] for cust in customer]
        self.assertEqual(revenues[0], Decimal('100'))
        self.assertEqual(revenues[1], Decimal('200'))

        customer = result.filter(customer=Customer.objects.get(email='customer3@test.com'))
        self.assertEqual(customer.count(), 0)

        customer = result.filter(customer=Customer.objects.get(email='customer4@test.com'))
        self.assertEqual(customer.count(), 2)
        revenues = [cust['cumulative_revenue'] for cust in customer]
        self.assertEqual(revenues[0], Decimal('100'))
        self.assertEqual(revenues[1], Decimal('200'))

        customer = result.filter(customer=Customer.objects.get(email='customer5@test.com'))
        self.assertEqual(customer.count(), 3)
        revenues = [cust['cumulative_revenue'] for cust in customer]
        self.assertEqual(revenues[0], Decimal('300'))
        self.assertEqual(revenues[1], Decimal('400'))
        self.assertEqual(revenues[2], Decimal('500'))


    def est_quick(self):
        response = upload_data(self, self.upload_url_catalog, 'test_data/test_analytics/catalogs/catalog_ltv.csv', user=self.test_user)
        self.assertEqual(response.status_code, 202)
        response = upload_data(self, self.upload_url_sales, 'test_data/sales_data.csv', user=self.test_user)
        self.assertEqual(response.status_code, 202)
        self.assertEqual(ImportIssue.objects.count(), 0)


    def est_analyze_sales(self):

        response = upload_data(self, self.upload_url_catalog, 'test_data/test_analytics/catalogs/catalog_analyze_sales.csv', user=self.test_user)
        self.assertEqual(response.status_code, 202)


        response = upload_data(self, self.upload_url_sales, 'test_data/test_analytics/func/test_analyze_sales.csv', user=self.test_user)
        self.assertEqual(response.status_code, 202)


        Analyzer = AnalyzeSales(stores_id=[self.store.id])
        product = Analyzer.func(products_id=(Product.objects.get(sku='SKU-000').id,))

        self.assertEqual(product.count(), 3)
        products = [prod for prod in product]

        self.assertEqual(products[2]['price_at_purchase'], Decimal('100.00'))
        self.assertEqual(products[2]['total_units_sold'], 6)
        self.assertEqual(products[2]['total_orders'], 3)

        self.assertEqual(products[1]['price_at_purchase'], Decimal('200.00'))
        self.assertEqual(products[1]['total_units_sold'], 3)
        self.assertEqual(products[1]['total_orders'], 2)

        self.assertEqual(products[0]['price_at_purchase'], Decimal('300.00'))
        self.assertEqual(products[0]['total_units_sold'], 1)
        self.assertEqual(products[0]['total_orders'], 1)


        product = Analyzer.func(products_id=(Product.objects.get(sku='SKU-001').id,))
        self.assertEqual(product.count(), 3)
        products = [prod for prod in product]

        self.assertEqual(products[2]['price_at_purchase'], Decimal('100.00'))
        self.assertEqual(products[2]['total_units_sold'], 7)
        self.assertEqual(products[2]['total_orders'], 4)

        self.assertEqual(products[1]['price_at_purchase'], Decimal('150.00'))
        self.assertEqual(products[1]['total_units_sold'], 7)
        self.assertEqual(products[1]['total_orders'], 4)

        self.assertEqual(products[0]['price_at_purchase'], Decimal('200.00'))
        self.assertEqual(products[0]['total_units_sold'], 7)
        self.assertEqual(products[0]['total_orders'], 4)


        product = Analyzer.func(products_id=(Product.objects.get(sku='SKU-002').id,))
        self.assertEqual(product.count(), 3)
        products = [prod for prod in product]

        self.assertEqual(products[2]['price_at_purchase'], Decimal('100.00'))
        self.assertEqual(products[2]['total_units_sold'], 7)
        self.assertEqual(products[2]['total_orders'], 3)

        self.assertEqual(products[1]['price_at_purchase'], Decimal('150.00'))
        self.assertEqual(products[1]['total_units_sold'], 7)
        self.assertEqual(products[1]['total_orders'], 3)

        self.assertEqual(products[0]['price_at_purchase'], Decimal('200.00'))
        self.assertEqual(products[0]['total_units_sold'], 7)
        self.assertEqual(products[0]['total_orders'], 3)


        product = Analyzer.func(products_id=(Product.objects.get(sku='SKU-003').id,))
        self.assertEqual(product.count(), 4)
        products = [prod for prod in product]

        self.assertEqual(products[3]['price_at_purchase'], Decimal('100.00'))
        self.assertEqual(products[3]['total_units_sold'], 5)
        self.assertEqual(products[3]['total_orders'], 2)

        self.assertEqual(products[2]['price_at_purchase'], Decimal('150.00'))
        self.assertEqual(products[2]['total_units_sold'], 5)
        self.assertEqual(products[2]['total_orders'], 2)

        self.assertEqual(products[1]['price_at_purchase'], Decimal('200.00'))
        self.assertEqual(products[1]['total_units_sold'], 5)
        self.assertEqual(products[1]['total_orders'], 2)

        self.assertEqual(products[0]['price_at_purchase'], Decimal('250.00'))
        self.assertEqual(products[0]['total_units_sold'], 5)
        self.assertEqual(products[0]['total_orders'], 2)


        product = Analyzer.func(products_id=(Product.objects.get(sku='SKU-004').id,))
        self.assertEqual(product.count(), 0)


        products = Analyzer.func(products_id=(Product.objects.get(sku='SKU-002').id,
                                              Product.objects.get(sku='SKU-003').id,
                                              Product.objects.get(sku='SKU-004').id))
        products = Analyzer.formulating()


    def est_cohort_analyze(self):

        response = upload_data(self, self.upload_url_catalog, 'test_data/test_analytics/catalogs/catalog_cohort_0.csv', user=self.test_user)
        self.assertEqual(response.status_code, 202)


        response = upload_data(self, self.upload_url_sales, 'test_data/test_analytics/func/test_cohort_0.csv', user=self.test_user)
        self.assertEqual(response.status_code, 202)

        another_store = Store.objects.create(company=self.company, name="TestStore1")

        response = upload_data(self, self.upload_url_catalog, 'test_data/test_analytics/catalogs/catalog_cohort_1.csv', store=another_store, user=self.test_user)
        self.assertEqual(response.status_code, 202)


        response = upload_data(self, self.upload_url_sales, 'test_data/test_analytics/func/test_cohort_1.csv', store=another_store, user=self.test_user)
        self.assertEqual(response.status_code, 202)

        CohortAnalyzer = CohortAnalyze(stores_id=[self.store.id])
        CohortAnalyzer.func()
        res = CohortAnalyzer.formulating()

        self.assertEqual(len(res), 4)
        self.assertEqual(res[0]['cohort'], 'Nov 2025')
        self.assertEqual(res[0]['cohort_size'], 10)
        self.assertEqual(res[0]['retention'], [100.0, 80.0, 50.0, 20.0])

        self.assertEqual(res[1]['cohort'], 'Mar 2026')
        self.assertEqual(res[1]['cohort_size'], 3)
        self.assertEqual(res[1]['retention'], [100.0, 100.0])

        self.assertEqual(res[2]['cohort'], 'Apr 2026')
        self.assertEqual(res[2]['cohort_size'], 1)
        self.assertEqual(res[2]['retention'], [100.0])

        self.assertEqual(res[3]['cohort'], 'Jun 2026')
        self.assertEqual(res[3]['cohort_size'], 1)
        self.assertEqual(res[3]['retention'], [100.0, 100.00])


class DashboardPreferencesAPITest(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user("testuser", "test@test.com", "password123")
        self.client.force_authenticate(user=self.user)
        self.widget_1 = {"id": str(uuid.uuid4()), "func": "revenue", "chart": {"type": "Line"}}
        self.widget_2 = {"id": str(uuid.uuid4()), "func": "ltv", "chart": {"type": "Line"}}
        self.company = Company.objects.create(
            name="Prefs Company",
            owner=self.user,
            dashboard_preferences=[self.widget_1, self.widget_2]
        )

    def test_get_preferences(self):
        url = reverse('dashboard-preferences')
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 2)

    def test_delete_widget_by_url_param(self):
        url = reverse('dashboard-preferences-detail', kwargs={'widget_id': self.widget_1["id"]})
        response = self.client.delete(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "deleted")
        self.company.refresh_from_db()
        self.assertEqual(len(self.company.dashboard_preferences), 1)
        self.assertEqual(self.company.dashboard_preferences[0]["id"], self.widget_2["id"])

    def test_delete_widget_by_query_param(self):
        url = f"{reverse('dashboard-preferences')}?id={self.widget_2['id']}"
        response = self.client.delete(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "deleted")
        self.company.refresh_from_db()
        self.assertEqual(len(self.company.dashboard_preferences), 1)
        self.assertEqual(self.company.dashboard_preferences[0]["id"], self.widget_1["id"])

    def test_delete_non_existent_widget(self):
        url = reverse('dashboard-preferences-detail', kwargs={'widget_id': "non-existent-id"})
        response = self.client.delete(url)
        self.assertEqual(response.status_code, 404)


@override_settings(CELERY_TASK_ALWAYS_EAGER=True, CELERY_TASK_EAGER_PROPAGATES=True)
class CacheInvalidationTest(APITestCase):
    def setUp(self):
        self.user_a = User.objects.create_user("cache_user_a", "a@cache.com", "password123")
        self.company_a = Company.objects.create(name="Company A", owner=self.user_a)
        self.store_a = Store.objects.create(name="Store A", company=self.company_a)

        self.user_b = User.objects.create_user("cache_user_b", "b@cache.com", "password123")
        self.company_b = Company.objects.create(name="Company B", owner=self.user_b)
        self.store_b = Store.objects.create(name="Store B", company=self.company_b)

    def test_catalog_upload_invalidates_only_target_company_cache(self):
        ver_a_before = get_company_cache_version(self.company_a.id)
        ver_b_before = get_company_cache_version(self.company_b.id)

        response = upload_data(
            self,
            reverse('store-data-upload'),
            'test_data/test_analytics/catalogs/products.csv',
            store=self.store_a,
            user=self.user_a,
        )
        self.assertEqual(response.status_code, 202)
        self.assertGreater(get_company_cache_version(self.company_a.id), ver_a_before)
        self.assertEqual(get_company_cache_version(self.company_b.id), ver_b_before)

    def test_sales_upload_invalidates_only_target_company_cache_and_analytics(self):
        Product.objects.create(name="Prod 1", sku="SKU-C1", store=self.store_a, current_price=Decimal('100.00'))
        customer = Customer.objects.create(company=self.company_a, email='c@cache.com')
        Order.objects.create(
            order_id='ORD-C1',
            customer=customer,
            store=self.store_a,
            total_price=Decimal('100.00'),
            order_date=datetime(2026, 7, 10, tzinfo=timezone.utc),
            status=Order.Status.COMPLETED,
        )

        self.client.force_authenticate(user=self.user_a)
        rev_url = reverse('revenue')
        params = {'start_date': '2026-07-01', 'end_date': '2026-07-15', 'stores_id': [str(self.store_a.id)]}
        first = self.client.get(rev_url, params)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(float(first.data['data'][0]['revenue']), 100.0)

        ver_a_before = get_company_cache_version(self.company_a.id)
        ver_b_before = get_company_cache_version(self.company_b.id)

        csv_file = SimpleUploadedFile(
            "sales_cache.csv",
            b"order_id,customer_email,product_sku,quantity,price,order_date,status\n"
            b"ORD-C2,c@cache.com,SKU-C1,2,100.00,2026-07-10,COMPLETED\n",
            content_type="text/csv",
        )
        upload_res = self.client.post(
            reverse('sales-data-upload'),
            {'file': csv_file, 'store_name': self.store_a.name},
            format='multipart',
        )
        self.assertEqual(upload_res.status_code, 202)
        self.assertGreater(get_company_cache_version(self.company_a.id), ver_a_before)
        self.assertEqual(get_company_cache_version(self.company_b.id), ver_b_before)

        after = self.client.get(rev_url, params)
        self.assertEqual(after.status_code, 200)
        self.assertEqual(float(after.data['data'][0]['revenue']), 300.0)


@override_settings(CELERY_TASK_ALWAYS_EAGER=True, CELERY_TASK_EAGER_PROPAGATES=True)
class ImportIssuesAndCacheTest(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user("issues_user", "issues@test.com", "password123")
        self.client.force_authenticate(user=self.user)
        self.company = Company.objects.create(name="Issues Co", owner=self.user)
        self.store = Store.objects.create(name="Main Store", company=self.company)
        self.issues_url = reverse('task-issues')
        self.object_detail_url = reverse('task-issues-object-detail')
        self.resolve_url = reverse('task-issues-resolve')

    def test_get_task_issues_and_filter_by_task_id(self):
        task1 = ImportTask.objects.create(
            company=self.company,
            store=self.store,
            task_id=str(uuid.uuid4()),
            file_name="sales_1.csv",
            status=ImportTask.Status.COMPLETED_WITH_WARNINGS,
        )
        task2 = ImportTask.objects.create(
            company=self.company,
            store=self.store,
            task_id=str(uuid.uuid4()),
            file_name="sales_2.csv",
            status=ImportTask.Status.COMPLETED_WITH_WARNINGS,
        )
        ImportIssue.objects.create(
            task=task1,
            type='CUSTOMER_MISMATCH',
            object_id='ORD-100',
            row_number=2,
            raw_data={'order_id': 'ORD-100', 'customer_email': 'a@test.com'},
        )
        ImportIssue.objects.create(
            task=task2,
            type='STATUS_MISMATCH',
            object_id='ORD-200',
            row_number=5,
            raw_data={'order_id': 'ORD-200', 'status': 'CANCELED'},
        )
        ImportIssue.objects.create(
            task=task2,
            type='MISSING_SKU',
            object_id='SKU-999',
            row_number=8,
            raw_data={'product_sku': 'SKU-999', 'price': '50.00'},
        )

        all_res = self.client.get(self.issues_url)
        self.assertEqual(all_res.status_code, 200)
        self.assertEqual(all_res.data['total_objects'], 3)
        self.assertEqual(all_res.data['total_issues'], 3)
        self.assertEqual(all_res.data['filtered_objects'], 3)
        self.assertEqual(all_res.data['page'], 1)
        self.assertEqual(all_res.data['total_pages'], 1)
        self.assertIn('entity_types', all_res.data['filters_meta'])
        self.assertIn('issue_types', all_res.data['filters_meta'])
        self.assertEqual({item['object_id'] for item in all_res.data['results']}, {'ORD-100', 'ORD-200', 'SKU-999'})

        paginated_res = self.client.get(self.issues_url, {'page': 2, 'page_size': 2})
        self.assertEqual(paginated_res.status_code, 200)
        self.assertEqual(paginated_res.data['total_pages'], 2)
        self.assertEqual(paginated_res.data['page'], 2)
        self.assertEqual(len(paginated_res.data['results']), 1)

        filtered_res = self.client.get(self.issues_url, {'tasks_id': task1.task_id})
        self.assertEqual(filtered_res.status_code, 200)
        self.assertEqual(filtered_res.data['filtered_objects'], 1)
        self.assertEqual(filtered_res.data['results'][0]['object_id'], 'ORD-100')
        self.assertEqual(filtered_res.data['results'][0]['conflicts'][0]['type'], 'CUSTOMER_MISMATCH')

        search_res = self.client.get(self.issues_url, {'search': 'SKU-999'})
        self.assertEqual(search_res.status_code, 200)
        self.assertEqual([r['object_id'] for r in search_res.data['results']], ['SKU-999'])

        entity_res = self.client.get(self.issues_url, {'entity_type': 'PRODUCT'})
        self.assertEqual(entity_res.status_code, 200)
        self.assertEqual([r['object_id'] for r in entity_res.data['results']], ['SKU-999'])

        type_res = self.client.get(self.issues_url, {'issue_type': 'STATUS_MISMATCH'})
        self.assertEqual(type_res.status_code, 200)
        self.assertEqual([r['object_id'] for r in type_res.data['results']], ['ORD-200'])

    def test_get_issue_object_detail_order_and_product(self):
        customer = Customer.objects.create(company=self.company, email='db@test.com')
        Order.objects.create(
            order_id='ORD-DET-1',
            customer=customer,
            store=self.store,
            total_price=Decimal('150.00'),
            order_date=datetime(2026, 7, 19, tzinfo=timezone.utc),
            status=Order.Status.COMPLETED,
        )
        root_cat = Category.objects.create(name='Electronics', company=self.company)
        child_cat = Category.objects.create(name='Phones', company=self.company, parent=root_cat)
        product = Product.objects.create(
            name='Draft SKU',
            sku='SKU-DET-1',
            store=self.store,
            current_price=Decimal('99.00'),
        )
        product.category.add(child_cat)

        task = ImportTask.objects.create(
            company=self.company,
            store=self.store,
            task_id=str(uuid.uuid4()),
            file_name='detail.csv',
            status=ImportTask.Status.COMPLETED_WITH_WARNINGS,
        )
        ImportIssue.objects.create(
            task=task,
            type='STATUS_MISMATCH',
            object_id='ORD-DET-1',
            row_number=2,
            raw_data={'status': 'CANCELED'},
        )
        ImportIssue.objects.create(
            task=task,
            type='DATE_MISMATCH',
            object_id='ORD-DET-1',
            row_number=3,
            raw_data={'order_date': '2026-07-19'},
        )
        ImportIssue.objects.create(
            task=task,
            type='DATE_MISMATCH',
            object_id='ORD-DET-1',
            row_number=4,
            raw_data={'order_date': '2026-07-21'},
        )
        ImportIssue.objects.create(
            task=task,
            type='MISSING_SKU',
            object_id='SKU-DET-1',
            row_number=5,
            raw_data={'product_name': 'Phone Pro', 'price': '120.00'},
        )
        ImportIssue.objects.create(
            task=task,
            type='STATUS_MISMATCH',
            object_id='ORD-ORPHAN',
            row_number=6,
            raw_data={'status': 'RETURNED'},
        )

        order_res = self.client.get(
            self.object_detail_url,
            {'entity_type': 'ORDER', 'store_id': str(self.store.id), 'object_id': 'ORD-DET-1'},
        )
        self.assertEqual(order_res.status_code, 200)
        self.assertTrue(order_res.data['exists_in_db'])
        self.assertEqual(len(order_res.data['current_db_summary']), 4)

        conflict_map = {f['field']: f for f in order_res.data['conflict_fields']}
        self.assertEqual([o['value'] for o in conflict_map['status']['options']], ['CM', 'CN'])
        self.assertEqual(len(conflict_map['order_date']['options']), 2)
        extra_map = {f['field']: f for f in order_res.data['extra_fields']}
        self.assertIn('customer', extra_map)
        self.assertIn('total_price', extra_map)

        prod_res = self.client.get(
            self.object_detail_url,
            {'entity_type': 'PRODUCT', 'store_id': str(self.store.id), 'object_id': 'SKU-DET-1'},
        )
        self.assertEqual(prod_res.status_code, 200)
        self.assertTrue(prod_res.data['exists_in_db'])
        prod_conflicts = {f['field']: f for f in prod_res.data['conflict_fields']}
        self.assertIn('name', prod_conflicts)
        self.assertIn('current_price', prod_conflicts)
        prod_extras = {f['field']: f for f in prod_res.data['extra_fields']}
        self.assertEqual(prod_extras['category_ids']['current_value'], [child_cat.id])
        self.assertIn('Electronics > Phones', [c['label'] for c in prod_extras['category_ids']['choices']])

        orphan_res = self.client.get(
            self.object_detail_url,
            {'entity_type': 'ORDER', 'store_id': str(self.store.id), 'object_id': 'ORD-ORPHAN'},
        )
        self.assertEqual(orphan_res.status_code, 200)
        self.assertFalse(orphan_res.data['exists_in_db'])
        self.assertEqual(orphan_res.data['conflict_fields'], [])

    def test_get_single_issue_detail_endpoint(self):
        task = ImportTask.objects.create(
            company=self.company,
            store=self.store,
            task_id=str(uuid.uuid4()),
            file_name='single.csv',
            status=ImportTask.Status.COMPLETED_WITH_WARNINGS,
        )
        issue = ImportIssue.objects.create(
            task=task,
            type='CUSTOMER_MISMATCH',
            object_id='ORD-SINGLE',
            row_number=10,
            raw_data={'customer_email': 'single@test.com'},
        )
        res = self.client.get(reverse('task-issues-detail', kwargs={'issue_id': issue.id}))
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['id'], issue.id)
        self.assertEqual(res.data['object_id'], 'ORD-SINGLE')
        self.assertEqual(res.data['row_number'], 10)
        self.assertEqual(res.data['raw_data'], {'customer_email': 'single@test.com'})

    def test_resolve_product_issue_updates_categories_and_price(self):
        cat_a = Category.objects.create(name='Cat A', company=self.company)
        cat_b = Category.objects.create(name='Cat B', company=self.company)
        product = Product.objects.create(
            name='Auto-drafted',
            sku='SKU-UPD-1',
            store=self.store,
            current_price=Decimal('10.00'),
        )
        product.category.add(cat_a)
        task = ImportTask.objects.create(
            company=self.company,
            store=self.store,
            task_id=str(uuid.uuid4()),
            file_name='prod.csv',
            status=ImportTask.Status.COMPLETED_WITH_WARNINGS,
        )
        issue = ImportIssue.objects.create(
            task=task,
            type='MISSING_SKU',
            object_id='SKU-UPD-1',
            row_number=3,
            raw_data={'product_sku': 'SKU-UPD-1', 'price': '10.00'},
        )
        ver_before = get_company_cache_version(self.company.id)
        res = self.client.post(
            self.resolve_url,
            {
                'issue_ids': [issue.id],
                'entity_type': 'PRODUCT',
                'object_id': 'SKU-UPD-1',
                'store_id': str(self.store.id),
                'resolved_data': {
                    'name': 'Final Product',
                    'current_price': '199.99',
                    'category_ids': [cat_b.id],
                },
            },
            format='json',
        )
        self.assertEqual(res.status_code, 201, res.data)
        product.refresh_from_db()
        self.assertEqual(product.name, 'Final Product')
        self.assertEqual(product.current_price, Decimal('199.99'))
        self.assertEqual(list(product.category.values_list('id', flat=True)), [cat_b.id])
        self.assertFalse(ImportIssue.objects.filter(id=issue.id).exists())
        self.assertGreater(get_company_cache_version(self.company.id), ver_before)

    def test_resolve_issue_updates_order_and_clears_cache(self):
        customer = Customer.objects.create(company=self.company, email='old@test.com')
        order = Order.objects.create(
            order_id='ORD-RES-1',
            customer=customer,
            store=self.store,
            total_price=Decimal('100.00'),
            order_date=datetime(2026, 7, 19, tzinfo=timezone.utc),
            status=Order.Status.COMPLETED,
        )
        task = ImportTask.objects.create(
            company=self.company,
            store=self.store,
            task_id=str(uuid.uuid4()),
            file_name="sales.csv",
            status=ImportTask.Status.COMPLETED_WITH_WARNINGS,
        )
        i1 = ImportIssue.objects.create(
            task=task,
            type='CUSTOMER_MISMATCH',
            object_id='ORD-RES-1',
            row_number=2,
            raw_data={'customer_email': 'newclient@test.com'},
        )
        i2 = ImportIssue.objects.create(
            task=task,
            type='DATE_MISMATCH',
            object_id='ORD-RES-1',
            row_number=3,
            raw_data={'order_date': '2026-07-20'},
        )

        ver_before = get_company_cache_version(self.company.id)
        res = self.client.post(
            self.resolve_url,
            {
                'issue_ids': [i1.id, i2.id],
                'entity_type': 'ORDER',
                'object_id': 'ORD-RES-1',
                'store_id': str(self.store.id),
                'resolved_data': {
                    'customer': 'newclient@test.com',
                    'status': 'CN',
                    'order_date': '2026-07-20',
                    'total_price': '250.50',
                },
            },
            format='json',
        )
        self.assertEqual(res.status_code, 201, res.data)

        order.refresh_from_db()
        self.assertEqual(order.customer.email, 'newclient@test.com')
        self.assertEqual(order.status, Order.Status.CANCELED)
        self.assertEqual(order.order_date.date().isoformat(), '2026-07-20')
        self.assertEqual(order.total_price, Decimal('250.50'))

        self.assertEqual(ImportIssue.objects.filter(id__in=[i1.id, i2.id]).count(), 0)
        task.refresh_from_db()
        self.assertEqual(task.status, ImportTask.Status.SUCCESS)
        self.assertGreater(get_company_cache_version(self.company.id), ver_before)

    def test_dismiss_orphaned_issue_with_empty_resolved_data(self):
        task = ImportTask.objects.create(
            company=self.company,
            store=self.store,
            task_id=str(uuid.uuid4()),
            file_name="orphan.csv",
            status=ImportTask.Status.COMPLETED_WITH_WARNINGS,
        )
        issue = ImportIssue.objects.create(
            task=task,
            type='STATUS_MISMATCH',
            object_id='ORD-MISSING',
            row_number=4,
            raw_data={'status': 'CANCELED'},
        )

        res = self.client.post(
            self.resolve_url,
            {
                'issue_ids': [issue.id],
                'entity_type': 'ORDER',
                'object_id': 'ORD-MISSING',
                'store_id': str(self.store.id),
                'resolved_data': {},
            },
            format='json',
        )
        self.assertEqual(res.status_code, 201, res.data)
        self.assertFalse(ImportIssue.objects.filter(id=issue.id).exists())
        task.refresh_from_db()
        self.assertEqual(task.status, ImportTask.Status.SUCCESS)

    def test_upload_sales_and_catalog_clear_cache(self):
        ver_before_cat = get_company_cache_version(self.company.id)
        cat_res = upload_data(
            self,
            reverse('store-data-upload'),
            'test_data/test_analytics/catalogs/products.csv',
            store=self.store,
            user=self.user,
        )
        self.assertEqual(cat_res.status_code, 202)
        self.assertGreater(get_company_cache_version(self.company.id), ver_before_cat)

        ver_before_sales = get_company_cache_version(self.company.id)
        sales_res = upload_data(
            self,
            reverse('sales-data-upload'),
            'test_data/sales_data.csv',
            store=self.store,
            user=self.user,
        )
        self.assertEqual(sales_res.status_code, 202)
        self.assertGreater(get_company_cache_version(self.company.id), ver_before_sales)

    def test_multi_tenant_sales_isolation(self):
        user_b = User.objects.create_user("user_b", "b@test.com", "password123")
        company_b = Company.objects.create(name="Company B", owner=user_b)
        store_b = Store.objects.create(name="Store B", company=company_b)

        Product.objects.create(name="Prod A", sku="SKU-SHARED", store=self.store, current_price=Decimal('100.00'))
        Product.objects.create(name="Prod B", sku="SKU-SHARED", store=store_b, current_price=Decimal('200.00'))

        csv_a = SimpleUploadedFile(
            "sales_a.csv",
            b"order_id,customer_email,product_sku,quantity,price,order_date,status\n"
            b"ORD-SHARED,client@shared.com,SKU-SHARED,1,100.00,2026-07-10,COMPLETED\n",
            content_type="text/csv",
        )
        csv_b = SimpleUploadedFile(
            "sales_b.csv",
            b"order_id,customer_email,product_sku,quantity,price,order_date,status\n"
            b"ORD-SHARED,client@shared.com,SKU-SHARED,2,200.00,2026-07-10,COMPLETED\n",
            content_type="text/csv",
        )

        self.client.force_authenticate(user=self.user)
        res_a = self.client.post(reverse('sales-data-upload'), {'file': csv_a, 'store_name': self.store.name}, format='multipart')
        self.assertEqual(res_a.status_code, 202)

        self.client.force_authenticate(user=user_b)
        res_b = self.client.post(reverse('sales-data-upload'), {'file': csv_b, 'store_name': store_b.name}, format='multipart')
        self.assertEqual(res_b.status_code, 202)

        self.assertEqual(ImportIssue.objects.count(), 0)
        order_a = Order.objects.get(store=self.store, order_id='ORD-SHARED')
        order_b = Order.objects.get(store=store_b, order_id='ORD-SHARED')
        self.assertEqual(order_a.total_price, Decimal('100.00'))
        self.assertEqual(order_b.total_price, Decimal('400.00'))
        self.assertNotEqual(order_a.customer_id, order_b.customer_id)

        rev_b = self.client.get(reverse('revenue'), {'start_date': '2026-07-01', 'end_date': '2026-07-15'})
        self.assertEqual(rev_b.status_code, 200)
        self.assertEqual(len(rev_b.data['data']), 1)
        self.assertEqual(float(rev_b.data['data'][0]['revenue']), 400.0)
