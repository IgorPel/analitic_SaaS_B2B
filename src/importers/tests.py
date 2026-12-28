import os
import uuid
from datetime import UTC, datetime
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APITestCase
from storages.backends.azure_storage import AzureStorage

from src.analytics.cache_utils import get_company_cache_version
from src.business.models import Category, Company, Customer, Order, Product, Store

from .models import ImportIssue, ImportTask
from .storage import delete_import_file, open_import_file, save_import_file


def upload_data(self, url, path, store=None, user=None):
    if not store:
        store = self.store

    if user:

        if hasattr(self.client, 'force_authenticate'):
            self.client.force_authenticate(user=user)
        else:
            self.client.force_login(user=user)

    src_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    file_path = os.path.join(src_dir, 'analytics', path)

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



# Create your tests here.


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

        self.assertEqual(str(issue), "Line: 5 type: [MISSING_SKU]\nDescription:\nSKU 'SKU-1003' created as draft.")
        self.assertEqual(issue.row_number, 5)


    def test_sales_api_orders(self):

        response = upload_data(self, self.upload_url, 'test_data/test_upload_sales/test_orders.csv', user=self.test_user)

        self.assertEqual(response.status_code, 202)
        self.assertEqual(Order.objects.count(), 7)
        self.assertEqual(ImportIssue.objects.count(), 3)
        self.assertEqual(Order.objects.filter(order_id='ORD-002').first().total_price, Decimal(280.00))

        email_issue = ImportIssue.objects.filter(type='CUSTOMER_MISMATCH').first()

        self.assertEqual(str(email_issue), "Line: 2 type: [CUSTOMER_MISMATCH]\nDescription:\nOrder ORD-001 have more than one customer email.")
        self.assertEqual(email_issue.row_number, 2)

        self.assertEqual(Order.objects.filter(order_id='ORD-003').first().status, Order.Status.COMPLETED)
        self.assertEqual(Order.objects.filter(order_id='ORD-004').first().status, Order.Status.CANCELED)
        self.assertEqual(Order.objects.filter(order_id='ORD-005').first().status, Order.Status.RETURNED)

        time_issue = ImportIssue.objects.filter(type='DATE_MISMATCH').first()
        self.assertEqual(str(time_issue), "Line: 10 type: [DATE_MISMATCH]\nDescription:\nOrder ORD-006 have different date.")
        self.assertEqual(time_issue.row_number, 10)

        status_issue = ImportIssue.objects.filter(type='STATUS_MISMATCH').first()
        self.assertEqual(str(status_issue), "Line: 12 type: [STATUS_MISMATCH]\nDescription:\nOrder ORD-007 have different status.")
        self.assertEqual(status_issue.row_number, 12)



@override_settings(
    CELERY_TASK_ALWAYS_EAGER=True,
    CELERY_TASK_EAGER_PROPAGATES=True,
    CACHES={
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "importers-test-cache",
        }
    },
)
class ImportIssuesAndCacheTest(APITestCase):
    def setUp(self):
        cache.clear()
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
            order_date=datetime(2026, 7, 19, tzinfo=UTC),            status=Order.Status.COMPLETED,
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
            order_date=datetime(2026, 7, 19, tzinfo=UTC),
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

    def test_upload_uppercase_csv_extension_accepted(self):
        self.client.force_authenticate(user=self.user)
        csv_file = SimpleUploadedFile(
            "UPPERCASE.CSV",
            b"product_sku,product_name,category_path,price\n"
            b"SKU-UP-1,Upper Product,Electronics > Audio,199.00\n",
            content_type="text/csv",
        )
        res = self.client.post(
            reverse('store-data-upload'),
            {'file': csv_file, 'store_name': self.store.name},
            format='multipart',
        )
        self.assertEqual(res.status_code, 202, res.data)
        self.assertTrue(Product.objects.filter(store=self.store, sku='SKU-UP-1').exists())

    def test_upload_without_company_returns_403(self):
        homeless_user = User.objects.create_user("homeless", "homeless@test.com", "password123")
        self.client.force_authenticate(user=homeless_user)
        csv_file = SimpleUploadedFile(
            "sales.csv",
            b"order_id,customer_email,product_sku,quantity,price,order_date,status\n"
            b"ORD-1,c@test.com,SKU-1,1,10.00,2026-07-10,COMPLETED\n",
            content_type="text/csv",
        )
        sales_res = self.client.post(
            reverse('sales-data-upload'),
            {'file': csv_file, 'store_name': 'Some Store'},
            format='multipart',
        )
        self.assertEqual(sales_res.status_code, 403)

        csv_store = SimpleUploadedFile(
            "catalog.csv",
            b"product_sku,product_name,category_path,price\n"
            b"SKU-1,Prod,Cat,10.00\n",
            content_type="text/csv",
        )
        store_res = self.client.post(
            reverse('store-data-upload'),
            {'file': csv_store, 'store_name': 'Some Store'},
            format='multipart',
        )
        self.assertEqual(store_res.status_code, 403)

    def test_warehouse_unspaced_category_path_and_total_rows(self):
        self.client.force_authenticate(user=self.user)
        csv_file = SimpleUploadedFile(
            "catalog_unspaced.csv",
            "product_sku,product_name,category_path,price\n"
            "SKU-CAT-1,Phone,Техніка>Електроніка>Смартфони,500.00\n".encode("utf-8"),
            content_type="text/csv",
        )
        res = self.client.post(
            reverse('store-data-upload'),
            {'file': csv_file, 'store_name': self.store.name},
            format='multipart',
        )
        self.assertEqual(res.status_code, 202, res.data)

        import_task = ImportTask.objects.get(task_id=res.data['task_id'])
        self.assertEqual(import_task.total_rows, 1)

        product = Product.objects.get(store=self.store, sku='SKU-CAT-1')
        smartphone_cat = Category.objects.get(company=self.company, name='Смартфони')
        self.assertIn(smartphone_cat, product.category.all())
        self.assertEqual(smartphone_cat.parent.name, 'Електроніка')
        self.assertEqual(smartphone_cat.parent.parent.name, 'Техніка')

    def test_sales_padded_sku_creates_draft_without_error(self):
        self.client.force_authenticate(user=self.user)
        csv_file = SimpleUploadedFile(
            "sales_padded_sku.csv",
            b"order_id,customer_email,product_sku,quantity,price,order_date,status\n"
            b"ORD-PAD-1,pad@test.com, SKU-NEW ,1,75.00,2026-07-10,COMPLETED\n",
            content_type="text/csv",
        )
        res = self.client.post(
            reverse('sales-data-upload'),
            {'file': csv_file, 'store_name': self.store.name},
            format='multipart',
        )
        self.assertEqual(res.status_code, 202, res.data)
        self.assertTrue(Product.objects.filter(store=self.store, sku='SKU-NEW').exists())
        self.assertTrue(ImportIssue.objects.filter(type='MISSING_SKU', object_id='SKU-NEW').exists())

    def test_check_task_status_company_isolation(self):
        own_task = ImportTask.objects.create(
            company=self.company,
            store=self.store,
            task_id=str(uuid.uuid4()),
            file_name="own.csv",
        )
        other_user = User.objects.create_user("other_status", "other@test.com", "password123")
        other_company = Company.objects.create(name="Other Co", owner=other_user)
        other_store = Store.objects.create(name="Other Store", company=other_company)
        other_task = ImportTask.objects.create(
            company=other_company,
            store=other_store,
            task_id=str(uuid.uuid4()),
            file_name="other.csv",
        )

        self.client.force_authenticate(user=self.user)
        own_res = self.client.get(reverse('check-task-status', kwargs={'task_id': own_task.task_id}))
        self.assertEqual(own_res.status_code, 200)
        self.assertEqual(own_res.data['task_id'], own_task.task_id)

        other_res = self.client.get(reverse('check-task-status', kwargs={'task_id': other_task.task_id}))
        self.assertEqual(other_res.status_code, 404)

    def test_storage_helpers_save_open_bom_seek_and_delete(self):
        bom_csv = SimpleUploadedFile(
            "bom_sample.csv",
            "\ufeffa,b\n1,2\n".encode("utf-8"),
            content_type="text/csv",
        )
        stored_path = save_import_file(bom_csv, self.company.id)
        try:
            self.assertTrue(stored_path.startswith(f"uploads/{self.company.id}/"))
            self.assertTrue(default_storage.exists(stored_path))

            with open_import_file(stored_path) as csv_file:
                line_count = sum(1 for _ in csv_file)
                self.assertEqual(line_count, 2)
                csv_file.seek(0)
                header = csv_file.readline().strip()
                self.assertEqual(header, "a,b")
        finally:
            delete_import_file(stored_path)

        self.assertFalse(default_storage.exists(stored_path))

    def test_upload_deletes_stored_file_after_processing(self):
        self.client.force_authenticate(user=self.user)
        company_prefix = f"uploads/{self.company.id}"
        before_files = set()
        if default_storage.exists(company_prefix):
            _, before_names = default_storage.listdir(company_prefix)
            before_files = set(before_names)

        valid_sales = SimpleUploadedFile(
            "cleanup_sales.csv",
            b"order_id,customer_email,product_sku,quantity,price,order_date,status\n"
            b"ORD-CLN-1,cln@test.com,SKU-CLN-1,1,10.00,2026-07-10,COMPLETED\n",
            content_type="text/csv",
        )
        res_valid = self.client.post(
            reverse('sales-data-upload'),
            {'file': valid_sales, 'store_name': self.store.name},
            format='multipart',
        )
        self.assertEqual(res_valid.status_code, 202, res_valid.data)

        empty_catalog = SimpleUploadedFile(
            "empty_catalog.csv",
            b"product_sku,product_name,category_path,price\n",
            content_type="text/csv",
        )
        res_empty = self.client.post(
            reverse('store-data-upload'),
            {'file': empty_catalog, 'store_name': self.store.name},
            format='multipart',
        )
        self.assertEqual(res_empty.status_code, 202, res_empty.data)
        empty_task = ImportTask.objects.get(task_id=res_empty.data['task_id'])
        self.assertEqual(empty_task.status, ImportTask.Status.FAILED)

        after_files = set()
        if default_storage.exists(company_prefix):
            _, after_names = default_storage.listdir(company_prefix)
            after_files = set(after_names)
        self.assertEqual(after_files, before_files)

    def test_azure_storage_backend_initializes_without_network(self):
        storage = AzureStorage(
            account_name="testaccount",
            account_key="dGVzdGtleQ==",
            azure_container="csv-imports",
            overwrite_files=False,
        )
        self.assertEqual(storage.account_name, "testaccount")
        self.assertEqual(storage.azure_container, "csv-imports")
        self.assertFalse(storage.overwrite_files)
