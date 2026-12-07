import csv
import os
import uuid
from datetime import datetime
from decimal import Decimal
from itertools import islice

from celery import shared_task
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime

from src.analytics.cache_utils import invalidate_company_cache
from src.analytics.models import (
    Category,
    Company,
    Customer,
    Order,
    OrderItem,
    Product,
    Store,
)

from .models import ImportIssue, ImportTask


def _parse_order_datetime(raw_date):
    raw_str = str(raw_date).strip()
    dt = parse_datetime(raw_str)
    if not dt:
        d = parse_date(raw_str)
        dt = datetime.combine(d, datetime.min.time()) if d else timezone.now()
    if timezone.is_naive(dt):
        dt = timezone.make_aware(dt)
    return dt


def build_catogory_map(company_id):
    categories = Category.objects.filter(company_id=company_id)
    id_map = {category.id: category for category in categories}

    category_map = {}

    def build_full_path(category):
        path_parts = []
        current = category
        while current is not None:
            path_parts.insert(0, current.name)
            current = id_map.get(current.parent_id)

        return " > ".join(path_parts)

    for category in categories:
        full_path = build_full_path(category)
        category_map[full_path] = category

    return category_map


@shared_task(bind=True)
def process_warehouse_data(self, file_path, store_id, company_id, origin_file_name=None):

    company = Company.objects.filter(id=company_id).first()
    if not company:
        raise Exception("Company not found")

    store = Store.objects.filter(company_id=company_id, id=store_id).first()

    if not store:
        return {"status": "error", "message": "Store not found"}

    import_task = ImportTask.objects.get_or_create(
        company=company,
        store=store,
        task_id=self.request.id or str(uuid.uuid4()),
        defaults={'file_name': origin_file_name or os.path.basename(file_path)},
    )[0]

    category_map = build_catogory_map(company_id)
    products = Product.objects.filter(store=store)
    products_map = {product.sku: product for product in products}
    categories_created_count = 0
    products_to_create = []
    m2m_links = []
    mistakes = []
    try:
        with open(file_path, 'r', encoding='utf-8-sig') as csv_file:
            row_count = sum(1 for _ in csv_file) - 1
            if row_count <= 0:
                if os.path.exists(file_path):
                    os.remove(file_path)
                import_task.status = ImportTask.Status.FAILED
                import_task.save()
                return {"status": "error", "message": "Файл порожній або містить лише заголовки"}

            import_task.total_rows = row_count
            import_task.save()

            csv_file.seek(0)
            reader = csv.DictReader(csv_file)

            for i, row in enumerate(reader):
                sku = row['product_sku'].strip()
                raw_category_path = row['category_path'].strip()
                part_categories = [cat.strip() for cat in raw_category_path.split('>') if cat.strip()]
                normalized_category_path = " > ".join(part_categories)

                if normalized_category_path and normalized_category_path not in category_map:
                    current_path = ""
                    parent_obj = None
                    for part in part_categories:
                        current_path = f"{current_path} > {part}" if current_path else part

                        if current_path not in category_map:
                            new_cat = Category.objects.create(
                                name=part,
                                parent=parent_obj,
                                company=company
                            )
                            category_map[current_path] = new_cat
                            categories_created_count += 1
                        parent_obj = category_map[current_path]

                if sku not in products_map:
                    new_product = Product(
                        name=row['product_name'].strip(),
                        sku=sku,
                        store=store,
                        current_price=row['price']
                    )
                    products_to_create.append(new_product)
                    products_map[sku] = new_product
                    if normalized_category_path:
                        m2m_links.append((sku, category_map[normalized_category_path]))
                else:
                    existing_product = products_map[sku]

                    if getattr(existing_product, 'id', None):
                        if str(existing_product.current_price) != str(row['price']):
                            mistakes.append({
                                'type': 'PRICE_UPDATE',
                                'product_sku': sku,
                                'old_price': existing_product.current_price,
                                'new_price': row['price']
                            })
                if i % 100 == 0:
                    try:
                        self.update_state(
                            state='PROCESSING',
                            meta={
                                'percent': int(i / row_count * 100)
                            }
                        )
                    except Exception:
                        pass
    except Exception as e:
        print("\n❌ ПОМИЛКА ПАРСИНГУ ДЛЯ process_warehouse_data ФАЙЛУ:")
        import traceback
        traceback.print_exc()

        if os.path.exists(file_path):
            os.remove(file_path)
        import_task.status = ImportTask.Status.FAILED
        import_task.save()
        return {
            "message": str(e)
        }
    finally:
        if os.path.exists(file_path):
            os.remove(file_path)

    if len(products_to_create) > 0:
        created_products = Product.objects.bulk_create(products_to_create)
        new_products_map = {product.sku: product for product in created_products}

        ProductCategoryThrough = Category.products.through

        through_objects_to_create = []

        for sku, cat_obj in m2m_links:
            prod_obj = new_products_map[sku]

            through_objects_to_create.append(
                ProductCategoryThrough(
                    product_id=prod_obj.id,
                    category_id=cat_obj.id
                )
            )

        if through_objects_to_create:
            ProductCategoryThrough.objects.bulk_create(through_objects_to_create)

    import_task.status = ImportTask.Status.SUCCESS
    import_task.save()
    invalidate_company_cache(company.id)
    return {
        "info": {
            "products_created": len(products_to_create),
            "category_created": categories_created_count
        },
        "notices": mistakes
    }


class TaskSalesUpload():

    def __init__(self, company, store, task_id, import_task):
        self.company = company
        self.store = store
        self.task_id = task_id
        self.issues_to_log = []
        self.import_task = import_task


        self.uncategorized_category, _ = Category.objects.get_or_create(
                name="Без категорії (Автоматично)",
                company=company,
                defaults={'parent': None}
            )

        self.Order_Status = {
                'COMPLETED': Order.Status.COMPLETED,
                'CANCELED': Order.Status.CANCELED,
                'RETURNED': Order.Status.RETURNED
        }

        self.rows_processed = 0
        self.total_issues_found = 0
        self.products_map = {p.sku: p for p in Product.objects.filter(store=self.store)}


    def ImportIssues(self, ErrorType, context, row_number, row):
        self.issues_to_log.append(
            ImportIssue(
                task=self.import_task,
                type=ErrorType,
                object_id=context,
                row_number=row_number,
                raw_data=row
            )
        )

    def collect_unique(self):
        self.unique_emails_in_batch = set()
        self.unique_skus_in_batch = set()
        self.unique_orders_in_batch = {}

        for i, row in enumerate(self.batch):
            self.unique_emails_in_batch.add(row['customer_email'].strip())
            self.unique_skus_in_batch.add(row['product_sku'].strip())

            order_id = row['order_id'].strip()

            quantity = int(row['quantity'])
            price = Decimal(row['price'])
            item_total = quantity * price

            if order_id not in self.unique_orders_in_batch:
                self.total_cost_order[order_id] = item_total
                self.unique_orders_in_batch[order_id] = {
                    'customer_email': row['customer_email'].strip(),
                    'date': row['order_date'],
                    'status': row['status'].strip().upper()
                }
            else:
                if row['customer_email'].strip() != self.unique_orders_in_batch[order_id]['customer_email']:
                    self.ImportIssues('CUSTOMER_MISMATCH', order_id, self.rows_processed + i + 1, row)

                if row['status'].strip().upper() != self.unique_orders_in_batch[order_id]['status']:
                    self.ImportIssues('STATUS_MISMATCH', order_id, self.rows_processed + i + 1, row)

                if row['order_date'].strip() != str(self.unique_orders_in_batch[order_id]['date']).strip():
                    self.ImportIssues('DATE_MISMATCH', order_id, self.rows_processed + i + 1, row)


                self.total_cost_order[order_id] += item_total


    def process_customers(self):
        existing_customers = Customer.objects.filter(company=self.company, email__in=self.unique_emails_in_batch)
        for c in existing_customers:
            self.customers_map[c.email] = c

        customers_to_create = []
        for email in self.unique_emails_in_batch:
            if email not in self.customers_map:
                customers_to_create.append(Customer(email=email, company=self.company))

        if customers_to_create:
            Customer.objects.bulk_create(customers_to_create)


            created_customers = Customer.objects.filter(
                email__in=[c.email for c in customers_to_create],
                company=self.company
            )
            for c in created_customers:
                self.customers_map[c.email] = c

    def process_products(self):
        missing_products = self.unique_skus_in_batch - set(self.products_map.keys())
        draft_products_to_create = []

        for sku in missing_products:
            draft_products_to_create.append(
                Product(
                    name=f"Auto-drafted for {sku}",
                    sku=sku,
                    store=self.store,
                    current_price=Decimal(next(row['price'] for row in self.batch if row['product_sku'].strip() == sku))
                )
            )

            first_row, row = next(
                ((i + self.rows_processed + 2, row) for i, row in enumerate(self.batch) if row['product_sku'].strip() == sku),
                (-1, None),
            )
            self.ImportIssues('MISSING_SKU', sku, first_row, row)

        if draft_products_to_create:
            Product.objects.bulk_create(draft_products_to_create)


            created_products = Product.objects.filter(
                sku__in=[p.sku for p in draft_products_to_create],
                store=self.store
            )

            for p in created_products:
                p.category.add(self.uncategorized_category)
                self.products_map[p.sku] = p

    def process_orders(self):
        self.orders_map = {}
        existing_orders = Order.objects.filter(
            store=self.store,
            order_id__in=self.unique_orders_in_batch.keys()
        ).select_related('customer')
        for o in existing_orders:
            self.orders_map[o.order_id] = o

        orders_to_create = []
        orders_to_update = []

        for order_id, order_data in self.unique_orders_in_batch.items():
            current_batch_sum = self.total_cost_order[order_id]
            dt = _parse_order_datetime(order_data['date'])
            if order_id not in self.orders_map:
                customer_obj = self.customers_map[order_data['customer_email']]

                orders_to_create.append(
                    Order(
                        order_id=order_id,
                        customer=customer_obj,
                        status=self.Order_Status.get(order_data['status'], Order.Status.COMPLETED),
                        order_date=dt,
                        store=self.store,
                        total_price=current_batch_sum
                    )
                )
            else:
                existing_order = self.orders_map[order_id]

                if order_data['customer_email'] != existing_order.customer.email:
                    row_number, row = next(
                        ((i + self.rows_processed + 2, row) for i, row in enumerate(self.batch)
                         if row['order_id'].strip() == order_id and row['customer_email'].strip() == order_data['customer_email']),
                        (-1, None)
                    )
                    self.ImportIssues('CUSTOMER_MISMATCH', order_id, row_number, row)

                if self.Order_Status.get(order_data['status']) != existing_order.status:
                    row_number, row = next(
                        ((i + self.rows_processed + 2, row) for i, row in enumerate(self.batch)
                         if row['order_id'].strip() == order_id and row['status'].strip().upper() == order_data['status']),
                        (-1, None)
                    )
                    self.ImportIssues('STATUS_MISMATCH', order_id, row_number, row)

                if dt != existing_order.order_date:
                    row_number, row = next(
                        ((i + self.rows_processed + 2, row) for i, row in enumerate(self.batch)
                         if row['order_id'].strip() == order_id and row['order_date'].strip() == str(order_data['date']).strip()),
                        (-1, None)
                    )
                    self.ImportIssues('DATE_MISMATCH', order_id, row_number, row)

                existing_order.total_price += current_batch_sum
                orders_to_update.append(existing_order)

        if orders_to_create:
            Order.objects.bulk_create(orders_to_create)


            created_orders = Order.objects.filter(
                order_id__in=[o.order_id for o in orders_to_create],
                store=self.store
            )
            for o in created_orders:
                self.orders_map[o.order_id] = o

        if orders_to_update:

            Order.objects.bulk_update(orders_to_update, ['total_price'])

    def process_order_item(self):
        order_items_to_create = []

        for row in self.batch:
            order_id = row['order_id'].strip()
            sku = row['product_sku'].strip()

            order_items_to_create.append(
                OrderItem(
                    order=self.orders_map[order_id],
                    product=self.products_map[sku],
                    quantity=int(row['quantity']),
                    price_at_purchase=Decimal(row['price'])
                )
            )

        OrderItem.objects.bulk_create(order_items_to_create)


    def process_batch(self, batch):
        self.batch = batch

        self.issues_to_log = []
        self.customers_map = {}
        self.total_cost_order = {}

        self.collect_unique()

        self.process_customers()
        self.process_products()
        self.process_orders()
        self.process_order_item()

        if self.issues_to_log:
            ImportIssue.objects.bulk_create(self.issues_to_log)

        return len(self.issues_to_log)


@shared_task(bind=True)
def process_sales_data(self, file_path, company_id, store_id, origin_file_name=None):

    company = Company.objects.filter(id=company_id).first()
    if not company:
        raise Exception("Company not found")

    store = Store.objects.filter(company_id=company_id, id=store_id).first()
    if not store:
        return {"status": "error", "message": "Store not found"}

    import_task = ImportTask.objects.get_or_create(
        company=company,
        store=store,
        task_id=self.request.id or str(uuid.uuid4()),
        defaults={'file_name': origin_file_name or os.path.basename(file_path)},
    )[0]

    smgads = TaskSalesUpload(company, store, self.request.id, import_task)


    rows_processed = 0
    total_issues_found = 0

    try:

        with open(file_path, mode='r', encoding='utf-8-sig') as f:
               row_count = sum(1 for _ in f) - 1

        if row_count <= 0:
            if os.path.exists(file_path):
                os.remove(file_path)
            import_task.status = ImportTask.Status.FAILED
            import_task.save()
            return {"status": "error", "message": "Файл порожній або містить лише заголовки"}

        import_task.total_rows = row_count
        import_task.save()


        with open(file_path, mode='r', encoding='utf-8-sig') as file:
            reader = csv.DictReader(file)

            while True:
                batch = list(islice(reader, 1000))

                if not batch:
                    break

                res = smgads.process_batch(batch)

                total_issues_found += res

                rows_processed += len(batch)
                smgads.rows_processed = rows_processed

                try:
                    self.update_state(
                            state='PROGRESS',
                            meta={
                                'processed': rows_processed,
                                'total': row_count,
                                'percent': int(rows_processed / row_count * 100)
                            }
                        )
                except Exception:
                    pass

    except Exception as e:
        print("\n❌ ПОМИЛКА ПАРСИНГУ ФАЙЛУ ДЛЯ process_sales_data:")
        import traceback
        traceback.print_exc()

        if os.path.exists(file_path):
            os.remove(file_path)

        import_task.status = ImportTask.Status.FAILED
        import_task.save()
        return {"status": "error", "message": str(e)}
    finally:
        if os.path.exists(file_path):
            os.remove(file_path)
        if rows_processed > 0:
            invalidate_company_cache(company.id)

    import_task.status = ImportTask.Status.SUCCESS if total_issues_found == 0 else ImportTask.Status.COMPLETED_WITH_WARNINGS
    import_task.save()
    return {
        "status": "success",
        "processed_rows": rows_processed,
        "has_issues": total_issues_found > 0,
        "issues_count": total_issues_found
    }
