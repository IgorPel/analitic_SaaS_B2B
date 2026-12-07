import math
import os
from collections import defaultdict
from datetime import datetime, time

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from rest_framework import serializers

from src.analytics.cache_utils import invalidate_company_cache
from src.analytics.models import Category, Customer, Order, Product

from .models import ImportIssue, ImportTask


class FileUploadSerializer(serializers.Serializer):
    file = serializers.FileField()
    store_name = serializers.CharField(max_length=255)

    def validate_file(self, value):
        ext = os.path.splitext(value.name)[1]
        if ext.lower() != '.csv':
            raise serializers.ValidationError('File must be .csv')
        return value


ORDER_STATUS_LABELS = {
    Order.Status.COMPLETED: 'Завершено',
    Order.Status.CANCELED: 'Скасовано',
    Order.Status.RETURNED: 'Повернено',
}

ISSUE_TYPE_META = {
    'CUSTOMER_MISMATCH': {'label': 'Різні email клієнта', 'entity_type': 'ORDER'},
    'STATUS_MISMATCH': {'label': 'Різні статуси', 'entity_type': 'ORDER'},
    'DATE_MISMATCH': {'label': 'Різні дати', 'entity_type': 'ORDER'},
    'MISSING_SKU': {'label': 'Товар створено як чернетку', 'entity_type': 'PRODUCT'},
}

def _normalize_status(value):
    RAW_STATUS_MAP = {
        'COMPLETED': Order.Status.COMPLETED,
        'CANCELED': Order.Status.CANCELED,
        'RETURNED': Order.Status.RETURNED,
    }

    if value is None:
        return ''

    upper = str(value).strip().upper()
    return RAW_STATUS_MAP.get(upper, upper)


def _parse_dt(raw_value):
    if raw_value is None or raw_value == '':
        return None

    if isinstance(raw_value, datetime):
        dt = raw_value
    else:
        raw_str = str(raw_value).strip()
        dt = parse_datetime(raw_str)
        if not dt:
            d = parse_date(raw_str)
            dt = datetime.combine(d, time.min) if d else None

    if dt and timezone.is_naive(dt):
        dt = timezone.make_aware(dt)

    return dt


def _format_dt_label(dt_or_raw, raw_source=None):
    dt = dt_or_raw if isinstance(dt_or_raw, datetime) else _parse_dt(dt_or_raw)

    if not dt:
        return str(dt_or_raw) if dt_or_raw else '—'

    date_only = isinstance(raw_source, str) and len(raw_source.strip()) == 10
    if date_only and dt.hour == 0 and dt.minute == 0:
        return dt.strftime('%d.%m.%Y')

    return dt.strftime('%d.%m.%Y %H:%M')


def _format_dt_input(dt):
    if not dt:
        return ''

    return dt.strftime('%Y-%m-%dT%H:%M')


def _build_category_choices(company):
    categories = list(Category.objects.filter(company=company).values('id', 'name', 'parent_id'))
    by_id = {c['id']: c for c in categories}

    def full_path(cat):
        parts = []
        curr = cat
        seen = set()
        while curr is not None and curr['id'] not in seen:
            seen.add(curr['id'])
            parts.insert(0, curr['name'])
            curr = by_id.get(curr['parent_id'])
        return ' > '.join(parts)

    choices = [{'value': c['id'], 'label': full_path(c)} for c in categories]
    choices.sort(key=lambda item: item['label'].lower())
    return choices

class ImportIssueSerializer(serializers.ModelSerializer):
    task_celery_id = serializers.CharField(source='task.task_id', read_only=True)
    store_id = serializers.UUIDField(source='task.store_id', read_only=True)
    file_name = serializers.CharField(source='task.file_name', read_only=True)
    class Meta:
        model = ImportIssue
        fields = ['id', 'task', 'task_celery_id', 'store_id', 'file_name', 'type', 'object_id', 'row_number', 'raw_data']


class IssuesSerializer(serializers.Serializer):
    tasks_id = serializers.ListField(child=serializers.CharField(), required=False)
    search = serializers.CharField(required=False, allow_blank=True, default='')
    entity_type = serializers.ChoiceField(choices=['ORDER', 'PRODUCT'], required=False, allow_blank=True)
    issue_type = serializers.CharField(required=False, allow_blank=True, default='')
    page = serializers.IntegerField(min_value=1, required=False, default=1)
    page_size = serializers.IntegerField(min_value=1, max_value=100, required=False, default=25)
    issues = serializers.SerializerMethodField()

    def get_issues(self, obj):
        company = obj.companies.first()
        tasks_id = self.validated_data.get('tasks_id')
        search = (self.validated_data.get('search') or '').strip()
        entity_type = self.validated_data.get('entity_type') or ''
        issue_type_filter = (self.validated_data.get('issue_type') or '').strip()
        page = self.validated_data.get('page', 1)
        page_size = self.validated_data.get('page_size', 25)

        filters_meta = {
            'entity_types': [
                {'value': 'ORDER', 'label': 'Замовлення'},
                {'value': 'PRODUCT', 'label': 'Товари'},
            ],
            'issue_types': [
                {'value': key, 'label': meta['label']}
                for key, meta in ISSUE_TYPE_META.items()
            ],
        }

        if not company:
            return {
                'total_objects': 0,
                'total_issues': 0,
                'filtered_objects': 0,
                'page': 1,
                'page_size': page_size,
                'total_pages': 1,
                'filters_meta': filters_meta,
                'results': [],
            }

        base_qs = ImportIssue.objects.filter(task__company=company)
        if tasks_id:
            base_qs = base_qs.filter(task__task_id__in=tasks_id)

        total_issues = base_qs.count()
        total_objects = len({
            ('PRODUCT' if t == 'MISSING_SKU' else 'ORDER', store_id, obj_id)
            for t, store_id, obj_id in base_qs.values_list('type', 'task__store_id', 'object_id')
        })

        filtered_qs = base_qs
        if entity_type == 'PRODUCT':
            filtered_qs = filtered_qs.filter(type='MISSING_SKU')
        elif entity_type == 'ORDER':
            filtered_qs = filtered_qs.exclude(type='MISSING_SKU')

        if search:
            filtered_qs = filtered_qs.filter(
                Q(object_id__icontains=search) | Q(task__file_name__icontains=search)
            )

        rows_qs = filtered_qs.values(
            'id',
            'type',
            'object_id',
            'row_number',
            'task__file_name',
            'task__store_id',
            'task__store__name',
        ).order_by('id')

        grouped_objects = {}

        ENTITY_LABELS = {
            'ORDER': 'Замовлення',
            'PRODUCT': 'Товар',
        }

        for issue in rows_qs:
            obj_id = issue['object_id']
            store_id = issue['task__store_id']
            i_type = issue['type']
            ent_type = 'PRODUCT' if i_type == 'MISSING_SKU' else 'ORDER'
            entity_key = (ent_type, store_id, obj_id)

            if entity_key not in grouped_objects:
                grouped_objects[entity_key] = {
                    'entity_type': ent_type,
                    'entity_label': ENTITY_LABELS.get(ent_type, ent_type),
                    'object_id': obj_id,
                    'store_id': str(store_id),
                    'store_name': issue['task__store__name'] or '',
                    'file_name': issue['task__file_name'] or '',
                    'issue_ids': [],
                    '_rows': set(),
                    'total_issues': 0,
                    '_conflicts_counts': defaultdict(int),
                }

            grp = grouped_objects[entity_key]
            grp['issue_ids'].append(issue['id'])
            grp['total_issues'] += 1
            if issue['row_number'] is not None and issue['row_number'] >= 0:
                grp['_rows'].add(issue['row_number'])
            grp['_conflicts_counts'][i_type] += 1

        groups = []
        for grp in grouped_objects.values():
            counts = grp.pop('_conflicts_counts')
            if issue_type_filter and issue_type_filter not in counts:
                continue
            rows_set = grp.pop('_rows')
            grp['rows'] = sorted(rows_set)
            grp['conflicts'] = [
                {
                    'type': t,
                    'label': ISSUE_TYPE_META.get(t, {}).get('label', t),
                    'count': cnt,
                }
                for t, cnt in counts.items()
            ]
            groups.append(grp)

        filtered_objects = len(groups)
        total_pages = max(1, math.ceil(filtered_objects / page_size))
        safe_page = min(page, total_pages)
        start_idx = (safe_page - 1) * page_size
        results = groups[start_idx:start_idx + page_size]

        return {
            'total_objects': total_objects,
            'total_issues': total_issues,
            'filtered_objects': filtered_objects,
            'page': safe_page,
            'page_size': page_size,
            'total_pages': total_pages,
            'filters_meta': filters_meta,
            'results': results,
        }


class IssueObjectDetailSerializer(serializers.Serializer):
    entity_type = serializers.ChoiceField(choices=['ORDER', 'PRODUCT'], required=True)
    store_id = serializers.UUIDField(required=True)
    object_id = serializers.CharField(max_length=255, required=True)
    tasks_id = serializers.ListField(child=serializers.CharField(), required=False)

    def _build_option_list(self, pairs, label_formatter=None):
        options = []
        seen = set()
        for value, source, label_arg in pairs:
            if value is None or value == '':
                continue
            dedup_key = str(value).strip()
            if dedup_key in seen:
                continue
            seen.add(dedup_key)
            options.append({
                'value': dedup_key,
                'label': label_formatter(dedup_key, label_arg) if label_formatter else dedup_key,
                'source': source,
            })
        return options

    def build_detail(self, company):
        if not company:
            return None

        entity_type = self.validated_data['entity_type']
        store_id = self.validated_data['store_id']
        object_id = self.validated_data['object_id']
        tasks_id = self.validated_data.get('tasks_id')

        issues_qs = ImportIssue.objects.filter(
            task__company=company,
            task__store_id=store_id,
            object_id=object_id,
        )
        if entity_type == 'PRODUCT':
            issues_qs = issues_qs.filter(type='MISSING_SKU')
        else:
            issues_qs = issues_qs.exclude(type='MISSING_SKU')

        if tasks_id:
            issues_qs = issues_qs.filter(task__task_id__in=tasks_id)

        issues = list(issues_qs.values('id', 'type', 'row_number', 'raw_data').order_by('id'))
        if not issues:
            return None

        issue_ids = [item['id'] for item in issues]
        raw_by_type = defaultdict(list)
        for item in issues:
            raw_by_type[item['type']].append(item.get('raw_data'))

        if entity_type == 'ORDER':
            db_obj = (
                Order.objects.select_related('customer')
                .filter(store_id=store_id, store__company=company, order_id=object_id)
                .first()
            )
        else:
            db_obj = (
                Product.objects.prefetch_related('category')
                .filter(store_id=store_id, store__company=company, sku=object_id)
                .first()
            )

        exists_in_db = db_obj is not None
        current_db_summary = []
        conflict_fields = []
        extra_fields = []

        status_choices = [{'value': k, 'label': v} for k, v in ORDER_STATUS_LABELS.items()]

        if exists_in_db and entity_type == 'ORDER':
            current_email = db_obj.customer.email if db_obj.customer else ''
            current_status = db_obj.status
            current_dt = db_obj.order_date
            current_dt_input = _format_dt_input(current_dt)
            current_price = str(db_obj.total_price)

            current_db_summary = [
                {'label': 'Email', 'value': current_email or '—'},
                {'label': 'Статус', 'value': ORDER_STATUS_LABELS.get(current_status, current_status)},
                {'label': 'Дата', 'value': _format_dt_label(current_dt)},
                {'label': 'Сума', 'value': f'{db_obj.total_price} ₴'},
            ]

            used_fields = set()

            if 'CUSTOMER_MISMATCH' in raw_by_type:
                pairs = [(current_email, 'Зараз у базі', None)]
                for raw in raw_by_type['CUSTOMER_MISMATCH']:
                    if isinstance(raw, dict):
                        pairs.append((raw.get('customer_email'), 'З файлу', None))
                options = self._build_option_list(pairs)
                conflict_fields.append({
                    'field': 'customer',
                    'label': 'Email клієнта',
                    'input_type': 'email',
                    'issue_type': 'CUSTOMER_MISMATCH',
                    'issue_label': ISSUE_TYPE_META['CUSTOMER_MISMATCH']['label'],
                    'current_value': current_email,
                    'default_choice': options[0]['value'] if options else None,
                    'options': options,
                })
                used_fields.add('customer')

            if 'STATUS_MISMATCH' in raw_by_type:
                pairs = [(_normalize_status(current_status), 'Зараз у базі', None)]
                for raw in raw_by_type['STATUS_MISMATCH']:
                    if isinstance(raw, dict):
                        pairs.append((_normalize_status(raw.get('status')), 'З файлу', None))
                options = self._build_option_list(
                    pairs,
                    label_formatter=lambda val, _: f'{ORDER_STATUS_LABELS.get(val, val)} ({val})',
                )
                conflict_fields.append({
                    'field': 'status',
                    'label': 'Статус замовлення',
                    'input_type': 'select',
                    'issue_type': 'STATUS_MISMATCH',
                    'issue_label': ISSUE_TYPE_META['STATUS_MISMATCH']['label'],
                    'current_value': current_status,
                    'default_choice': options[0]['value'] if options else None,
                    'options': options,
                    'choices': status_choices,
                })
                used_fields.add('status')

            if 'DATE_MISMATCH' in raw_by_type:
                date_options = []
                seen_dts = set()

                def add_date_opt(raw_val, source):
                    parsed = _parse_dt(raw_val)
                    if not parsed:
                        return
                    if parsed in seen_dts:
                        return
                    seen_dts.add(parsed)
                    date_options.append({
                        'value': parsed.isoformat(),
                        'label': _format_dt_label(parsed, raw_source=raw_val),
                        'source': source,
                    })

                add_date_opt(current_dt, 'Зараз у базі')
                for raw in raw_by_type['DATE_MISMATCH']:
                    if isinstance(raw, dict):
                        add_date_opt(raw.get('order_date'), 'З файлу')

                conflict_fields.append({
                    'field': 'order_date',
                    'label': 'Дата замовлення',
                    'input_type': 'datetime-local',
                    'issue_type': 'DATE_MISMATCH',
                    'issue_label': ISSUE_TYPE_META['DATE_MISMATCH']['label'],
                    'current_value': current_dt_input,
                    'default_choice': date_options[0]['value'] if date_options else None,
                    'options': date_options,
                })
                used_fields.add('order_date')

            all_order_editable = [
                {'field': 'customer', 'label': 'Email клієнта', 'input_type': 'email', 'current_value': current_email},
                {'field': 'status', 'label': 'Статус замовлення', 'input_type': 'select', 'current_value': current_status, 'choices': status_choices},
                {'field': 'order_date', 'label': 'Дата замовлення', 'input_type': 'datetime-local', 'current_value': current_dt_input},
                {'field': 'total_price', 'label': 'Загальна сума', 'input_type': 'number', 'current_value': current_price},
            ]
            extra_fields = [f for f in all_order_editable if f['field'] not in used_fields]

        elif exists_in_db and entity_type == 'PRODUCT':
            current_name = db_obj.name
            current_price = str(db_obj.current_price)
            current_cat_ids = sorted(int(cid) for cid in db_obj.category.values_list('id', flat=True))

            current_db_summary = [
                {'label': 'Назва', 'value': current_name or '—'},
                {'label': 'Ціна', 'value': f'{db_obj.current_price} ₴'},
            ]

            used_fields = set()
            if 'MISSING_SKU' in raw_by_type:
                name_pairs = [(current_name, 'Зараз у базі', None)]
                price_pairs = [(current_price, 'Зараз у базі', None)]
                for raw in raw_by_type['MISSING_SKU']:
                    if isinstance(raw, dict):
                        name_pairs.append((raw.get('product_name'), 'З файлу', None))
                        price_pairs.append((raw.get('price'), 'З файлу', None))

                name_options = self._build_option_list(name_pairs)
                price_options = self._build_option_list(
                    price_pairs,
                    label_formatter=lambda val, _: f'{val} ₴',
                )

                conflict_fields.extend([
                    {
                        'field': 'name',
                        'label': 'Назва товару',
                        'input_type': 'text',
                        'issue_type': 'MISSING_SKU',
                        'issue_label': ISSUE_TYPE_META['MISSING_SKU']['label'],
                        'current_value': current_name,
                        'default_choice': name_options[0]['value'] if name_options else None,
                        'options': name_options,
                    },
                    {
                        'field': 'current_price',
                        'label': 'Поточна ціна',
                        'input_type': 'number',
                        'issue_type': 'MISSING_SKU',
                        'issue_label': ISSUE_TYPE_META['MISSING_SKU']['label'],
                        'current_value': current_price,
                        'default_choice': price_options[0]['value'] if price_options else None,
                        'options': price_options,
                    },
                ])
                used_fields.update({'name', 'current_price'})

            extra_fields = [
                {
                    'field': 'category_ids',
                    'label': 'Категорії товару',
                    'input_type': 'multiselect',
                    'current_value': current_cat_ids,
                    'choices': _build_category_choices(company),
                }
            ]

        return {
            'entity_type': entity_type,
            'object_id': object_id,
            'store_id': str(store_id),
            'exists_in_db': exists_in_db,
            'issue_ids': issue_ids,
            'current_db_summary': current_db_summary,
            'conflict_fields': conflict_fields,
            'extra_fields': extra_fields,
        }


class OrderSerializer(serializers.Serializer):
    id = serializers.UUIDField(required=False)
    order_id = serializers.CharField(max_length=255, required=False)
    customer = serializers.EmailField(max_length=255, required=False)
    store = serializers.UUIDField(required=False)
    total_price = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=0, required=False)
    order_date = serializers.DateTimeField(
        required=False,
        input_formats=['iso-8601', '%Y-%m-%d', '%Y-%m-%d %H:%M:%S', '%Y-%m-%dT%H:%M', '%Y-%m-%dT%H:%M:%S']
    )
    status = serializers.ChoiceField(choices=Order.Status.choices, required=False)


class ProductSerializer(serializers.Serializer):
    id = serializers.UUIDField(required=False)
    name = serializers.CharField(max_length=100, required=False)
    sku = serializers.CharField(max_length=100, required=False)
    category = serializers.ListField(child=serializers.IntegerField(), required=False)
    category_ids = serializers.ListField(child=serializers.IntegerField(), required=False)
    store = serializers.UUIDField(required=False)
    current_price = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=0, required=False)


class ResolveIssueSerializer(serializers.Serializer):
    issue_ids = serializers.ListField(child=serializers.IntegerField(), allow_empty=False, required=True)
    entity_type = serializers.ChoiceField(choices=['ORDER', 'PRODUCT'], required=True)
    object_id = serializers.CharField(max_length=255, required=True)
    resolved_data = serializers.DictField(required=False, default=dict)
    store_id = serializers.UUIDField(required=True)

    def validate(self, data):
        company = self.context['company']
        entity_type = data['entity_type']
        object_id = data['object_id']
        store_id = data['store_id']
        unique_issue_ids = set(data['issue_ids'])
        raw_resolved_data = data.get('resolved_data', {})

        count = ImportIssue.objects.filter(
            id__in=unique_issue_ids,
            object_id=object_id,
            task__store_id=store_id,
            task__company=company
        ).count()

        if count != len(unique_issue_ids):
            raise serializers.ValidationError({"issue_ids": "Some issue IDs do not exist or do not belong to this object."})

        if raw_resolved_data:
            table, field_name, serializer_cls = (
                (Order, 'order_id', OrderSerializer)
                if entity_type == 'ORDER'
                else (Product, 'sku', ProductSerializer)
            )

            if not table.objects.filter(store_id=store_id, store__company=company, **{field_name: object_id}).exists():
                raise serializers.ValidationError({"object_id": f"{entity_type} with ID '{object_id}' does not exist in this store."})

            nested_serializer = serializer_cls(data=raw_resolved_data)
            nested_serializer.is_valid(raise_exception=True)
            data['resolved_data'] = nested_serializer.validated_data
        else:
            data['resolved_data'] = {}

        return data

    def save(self):
        company = self.context['company']
        entity_type = self.validated_data['entity_type']
        object_id = self.validated_data['object_id']
        store_id = self.validated_data['store_id']
        resolved_data = self.validated_data.get('resolved_data', {})
        issue_ids = self.validated_data['issue_ids']

        with transaction.atomic():
            issues_qs = ImportIssue.objects.filter(
                id__in=issue_ids,
                object_id=object_id,
                task__store_id=store_id,
                task__company=company
            )

            if entity_type == 'ORDER' and resolved_data:
                order = Order.objects.select_for_update().get(store_id=store_id, store__company=company, order_id=object_id)

                if 'customer' in resolved_data:
                    customer, _ = Customer.objects.get_or_create(company=company, email=resolved_data['customer'])
                    order.customer = customer
                if 'order_date' in resolved_data:
                    order.order_date = resolved_data['order_date']
                if 'status' in resolved_data:
                    order.status = resolved_data['status']
                if 'total_price' in resolved_data:
                    order.total_price = resolved_data['total_price']

                order.save()

            elif entity_type == 'PRODUCT' and resolved_data:
                product = Product.objects.select_for_update().get(
                    store_id=store_id,
                    store__company=company,
                    sku=object_id,
                )
                if 'name' in resolved_data:
                    product.name = resolved_data['name']
                if 'current_price' in resolved_data:
                    product.current_price = resolved_data['current_price']
                product.save()

                cat_ids = resolved_data.get('category_ids', resolved_data.get('category'))
                if cat_ids is not None:
                    categories = Category.objects.filter(company=company, id__in=cat_ids)
                    product.category.set(categories)

            affected_task_ids = list(issues_qs.values_list('task_id', flat=True).distinct())
            deleted_count, _ = issues_qs.delete()

            for t_id in affected_task_ids:
                if not ImportIssue.objects.filter(task_id=t_id).exists():
                    ImportTask.objects.filter(id=t_id).update(status=ImportTask.Status.SUCCESS)

        invalidate_company_cache(company.id)
        return {
            "status": "resolved",
            "object_id": object_id,
            "deleted_issues": deleted_count
        }
