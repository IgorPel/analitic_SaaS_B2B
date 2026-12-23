import bisect
from abc import ABC, abstractmethod
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Tuple

from django.db import models
from django.db.models import (
    Avg,
    Count,
    F,
    Max,
    Min,
    QuerySet,
    Sum,
)

from src.business.models import Company, Customer, Order, OrderItem


def find_nearest_index(data, target_value, key):
    """Повертає індекс для вставки target_value у відсортований за ключем key список словників data."""
    some = [r[key] for r in data]
    return bisect.bisect_left(some, target_value)


def DefaultValue(default_value, type_value, **kwards):
    """Стратегія заповнення пропусків константою, приведеною до type_value."""
    return type_value(default_value)


def DefaultValueLeft(key_fill, data, default_value, type_value, target_key, **kwards):
    """Стратегія forward-fill: бере значення target_key з найближчого попереднього запису або default_value."""
    index = find_nearest_index(data, key_fill['value'], key_fill['key'])

    if index > 0:
        return data[index - 1][target_key]
    else:
        return type_value(default_value)


def DefaultValueRight(key_fill, data, target_key, **kwargs):
    """Стратегія backward-fill: бере значення target_key з найближчого наступного запису (або останнього). Піднімає IndexError для порожнього data."""
    if len(data) == 0:
        raise IndexError

    index = find_nearest_index(data, key_fill['value'], key_fill['key'])
    if index < len(data):
        return data[index][target_key]
    else:
        return data[-1][target_key]


class BasicAnalytics(ABC):
    """
    Базовий клас для аналітики, який надає пайплайн фільтрації,
    агрегації, постобробки та форматування результатів у JSON.
    """

    _result: QuerySet = None                # QuerySet для збереження проміжних результатів запитів
    _listed_result: List[Dict] = None       # Матеріалізований список словників із сирими даними з БД (до форматування в JSON)
    _table: models.Model = None             # Модель Django, над якою виконується аналітика

    _standart_pre_values: List[str] = []    # Декларація пре-полів
    _standart_post_values: List[str] = []   # Декларація пост-полів

    _standart_order: List[str] = []         # Список стандартних полів для сортування результатів у _post_order_by
    _additional_cols: List[str] = []        # Додаткові обчислювані/анотовані поля, які додаються до possible_fields() для валідації

    _format_map: dict[str, Tuple[str, callable]] = None  # Мапа форматування {json_key: (db_key, formatter_callable)}

    _graphs: str = None                     # Поле, значення якого розділяють ряди (лінії/серії) та додаються як префікс "<серія>/<json_key>"
    _x_axis: str = None                     # Поле осі X, за яким об'єднуються серії в одному об'єкті при активному graphs (без префікса)
    _company: Company = None                # Компанія, для якої виконується аналітика (обов'язкова для ізоляції даних)

    # Фіксований порядок кроків пайплайна до та після виконання func()
    _pre_pipeline: List[str] = ['_pre_stories', '_pre_statuses', '_pre_dates', '_pre_values', '_pre_group_and_limit']
    _post_pipeline: List[str] = ['_post_order_by', '_post_limit', '_post_listed_result', '_post_fill_gaps']

    def _format_graph_key(self, value):
        """Форматує ключ серії для графіка у рядок через str(value)."""
        return str(value)

    def _pre_values(self):
        """Застосовує .values(...) до QuerySet за self.fields (якщо всі поля допустимі) або за _standart_pre_values."""
        if self.fields:
            base_fields = self.possible_fields()
            for field in self.fields:
                if field not in base_fields:
                    return
            self._result = self._result.values(*self.fields)
        else:
            self._result = self._result.values(*self._standart_pre_values)

    def _post_listed_result(self):
        """Матеріалізує self._result у список словників (_listed_result) за полями _standart_post_values."""
        self._listed_result = list(self._result.values(*self._standart_post_values)) if self._result is not None else None

    def _run_methods_by_prefix(self, prefix: str):
        """Послідовно викликає методи з _pre_pipeline (якщо prefix == '_pre_') або з _post_pipeline."""
        methods = self._pre_pipeline if prefix == '_pre_' else self._post_pipeline
        for method_name in methods:
            method = getattr(self, method_name, None)
            if callable(method):
                method()

    def __init__(self, **kwards):
        """Ініціалізує параметри фільтрації, обмежень, групування та заповнення пропусків.

        Структура параметра `fill_blank`:
        {
            'key': str,          # Поле осі/кроку, за яким виявляються пропуски (напр., 'days')
            'uniques': str,      # Поле унікальної серії/сутності (напр., 'customer')
            'data_type': str,    # 'date' для дат (UTC ISO) або числовий тип за замовчуванням
            'delta': {
                'func': str,     # 'timedelta' | 'float' | 'int'
                'per': str,      # Kwarg для timedelta (напр., 'days'), якщо data_type == 'date'
                'value': int | float,  # Розмір кроку
            },
            'method': 'AtoZ' | 'in_container',  # 'AtoZ' генерує діапазон [start..end]; 'in_container' бере наявні ключі з self._result
            'start': str | float | None,        # Початок діапазону для 'AtoZ' (ISO-рядок дати при data_type == 'date')
            'end': str | float | None,          # Кінець діапазону для 'AtoZ' (ISO-рядок дати при data_type == 'date')
            'to_fill': {
                '<field>': ['DefaultValue' | 'DefaultValueLeft' | 'DefaultValueRight', default_value],
                # Стратегія і базове значення (DefaultValueRight ігнорує default_value)
            },
        }

        Структура параметра `group_and_limit` (виконується у _pre_pipeline до func()):
        {
            'group_by': {
                '<field>': 'F' | 'Sum' | 'Avg' | 'Count' | 'Max' | 'Min',
                # Перше поле з 'F' стає основним ключем групування; агрегації отримують суфікс '<field>_<func_lower>'
            },
            'limit': int,                # Кількість топ-значень основного ключа групування
            'order_by': list[str] | str, # Поля сортування перед зрізом top_ids
        }
        """
        self._company = kwards.pop('company', None)                 # Компанія, для якої виконується аналітика
        self.stores = kwards.pop('stores_id', None)                 # Список UUID магазинів для фільтрації
        self.statuses = kwards.pop('statuses', None)                # Список статусів замовлень (за замовчуванням — COMPLETED)
        self.start_date = kwards.pop('start_date', None)            # Початкова дата періоду фільтрації
        self.end_date = kwards.pop('end_date', None)                # Кінцева дата періоду (якщо None, у within_dates() береться поточний час)
        self.fields = kwards.pop('fields', None)                    # Список полів для вибірки у _pre_values
        self.orders_by = kwards.pop('orders_by', None)              # Список полів для сортування у _post_order_by
        self.limit = kwards.pop('limits', None)                     # Ліміт кількості рядків QuerySet у _post_limit (після func())
        self.fill_blank = kwards.pop('fill_blank', False)           # Налаштування заповнення пропусків у _post_fill_gaps
        self.final_limit = kwards.pop('final_limit', None)          # Зріз фінального JSON-списку в кінці formulating()
        self.group_and_limit = kwards.pop('group_and_limit', None)  # Налаштування попереднього відбору топ-N груп у _pre_group_and_limit
        self._extra_params = kwards                                 # Додаткові параметри підкласів (наприклад, unique_dates для LTV)

    @classmethod
    def _get_right(self, raw, key):
        """Повертає значення за key зі словника/об'єкта; для 'customer' вважає raw ідентифікатором Customer і дістає email із БД."""
        match key:
            case 'days':
                return raw.get('days') if isinstance(raw, dict) else getattr(raw, 'days', None)
            case 'revenue':
                return raw.get('revenue') if isinstance(raw, dict) else getattr(raw, 'revenue', None)
            case 'cumulative_revenue':
                return raw.get('cumulative_revenue') if isinstance(raw, dict) else getattr(raw, 'cumulative_revenue', None)
            case 'total_price':
                return raw.get('total_price') if isinstance(raw, dict) else getattr(raw, 'total_price', None)
            case 'customer':
                return Customer.objects.get(id=raw).email if raw is not None and Customer.objects.filter(id=raw).exists() else "Unknown_Customer"
            case _:
                return raw.get(key) if isinstance(raw, dict) else getattr(raw, key, None)

    @classmethod
    def formulating_raw(cls, raw_data, format_map, multiple: Tuple[str, str, callable] = None):
        """Перетворює сирі рядки raw_data у список словників JSON згідно з format_map.

        Якщо передано multiple = (x_axis_db_key, graph_db_key, key_formatter), то всі поля,
        крім x_axis_db_key, отримують ключ '<formatted_graph_val>/<json_key>'.
        Для None-значень підставляється рядок 'Error to <db_key>: 404'.
        """
        json = []
        for row in raw_data:
            formulated_row = {}

            # Перевірка чи треба форматувати ключ серії для графіка
            if multiple is not None:
                key_name = multiple[1]
                raw_graph_val = row.get(key_name) if isinstance(row, dict) else getattr(row, key_name, None)
                formatted_graph_val = multiple[2](key_name, raw_graph_val) if multiple[2] else str(raw_graph_val)
            else:
                formatted_graph_val = None

            for json_key, (db_key, formatter) in format_map.items():
                raw_value = row.get(db_key) if isinstance(row, dict) else getattr(row, db_key, None)
                final_json_key = f'{formatted_graph_val}/{json_key}' if multiple is not None and db_key != multiple[0] else json_key
                formulated_row[final_json_key] = formatter(raw_value) if raw_value is not None else f'Error to {db_key}: 404'

            json.append(formulated_row)
        return json

    def _post_fill_gaps(self):
        """Заповнює відсутні комбінації (key, unique) у self._listed_result для методів 'AtoZ' або 'in_container' та сортує за key."""
        if not self.fill_blank or self._listed_result is None or len(self._listed_result) == 0:
            return

        key_field = self.fill_blank['key']
        unique_field = self.fill_blank['uniques']

        funce = {'timedelta': timedelta, 'float': float, 'int': int}
        types = {key: type(value) for key, value in self._listed_result[0].items() if value is not None}
        func, per, value = self.fill_blank['delta']['func'], self.fill_blank['delta']['per'], self.fill_blank['delta']['value']
        is_date = self.fill_blank.get('data_type') == 'date'

        # Список значень key_field, які потрібно заповнити (залежно від методу 'AtoZ' або 'in_container')
        to_fill = []

        delta = funce[func](**{per: value}) if is_date else funce[func](value)

        if self.fill_blank['method'] == 'AtoZ':
            start = datetime.fromisoformat(self.fill_blank['start']).replace(tzinfo=timezone.utc) if is_date else self.fill_blank['start']
            end = datetime.fromisoformat(self.fill_blank['end']).replace(tzinfo=timezone.utc) if is_date else self.fill_blank['end']
            while start <= end:
                to_fill.append(start)
                start += delta
        elif self.fill_blank['method'] == 'in_container':
            res = self._result.values(key_field).distinct()
            to_fill = list(res.values_list(key_field, flat=True))

        # Унікальні значення unique_field у self._result
        uniques = set(self._result.values_list(unique_field, flat=True).distinct())

        # Словник {unique_value: [rows]} для сортування та заповнення пропусків
        unique_data = defaultdict(list)

        # Словник {key_value: set(unique_values)} для відстеження наявних комбінацій (key, unique) у self._listed_result
        som = defaultdict(set)

        for row in self._listed_result:
            unique_value = row[unique_field]
            key_value = row[key_field]

            som[key_value].add(unique_value)
            unique_data[unique_value].append(row)

        for u in unique_data:
            unique_data[u].sort(key=lambda r: r[key_field])

        # Стратегії заповнення пропусків
        defaults_funcs = {
            'DefaultValue': DefaultValue,
            'DefaultValueLeft': DefaultValueLeft,
            'DefaultValueRight': DefaultValueRight
        }

        for item in to_fill:
            # Визначаємо унікальні значення unique_field, які відсутні для поточного key_field
            not_present_uniques = uniques - som[item]

            for unique in not_present_uniques:
                new_row = {key_field: item, unique_field: unique}
                for key, (default_func, default_value) in self.fill_blank['to_fill'].items():
                    new_row[key] = defaults_funcs[default_func](
                        key_fill={'key': key_field, 'value': item},
                        data=unique_data[unique],
                        default_value=default_value,
                        type_value=types.get(key, float),
                        target_key=key
                    )
                self._listed_result.append(new_row)
                unique_data[unique].append(new_row)
                unique_data[unique].sort(key=lambda r: r[key_field])

        self._listed_result.sort(key=lambda r: r[key_field])

    def modificator_decorater(func):
        """Декоратор життєвого циклу запиту: фільтрує за компанією, запускає _pre_pipeline, викликає func(), застосовує _post_pipeline і повертає self._result."""

        def wrapper(self, *args, **kwards):
            if self._company is not None:
                if self._table is Order:
                    self._result = self._table.objects.filter(store__company=self._company)
                elif self._table is OrderItem:
                    self._result = self._table.objects.filter(order__store__company=self._company)
                else:
                    self._result = self._table.objects.filter(company=self._company)
            else:
                raise ValueError("Company must be provided for analytics.")

            self._run_methods_by_prefix('_pre_')

            if not self._result.exists():
                return None

            func(self, *args, **kwards)

            if self._result is not None:
                self._run_methods_by_prefix('_post_')

            return self._result

        return wrapper

    @abstractmethod
    @modificator_decorater
    def func(self, **kwards) -> QuerySet:
        """Абстрактний метод основної логіки аналітики: оновлює self._result, а повертає його декоратор modificator_decorater."""
        pass

    def formulating(self, format_map=None, graphs=None, x_axis=None, **kwards):
        """Формує фінальний JSON-список: при active graphs (не None і не 'No') групує серії за x_axis, інакше форматує напряму; застосовує final_limit."""
        if isinstance(graphs, str):
            graphs = graphs.strip('"\'')

        graphs = graphs if graphs is not None else self._graphs
        format_map = format_map if format_map is not None else self._format_map
        x_axis = x_axis if x_axis is not None else self._x_axis

        if not self._result.exists() and not self._listed_result:
            return []

        final_json = []
        if graphs is not None and graphs != "No":
            grouped_data = defaultdict(list)
            data_source = self._listed_result if self._listed_result else self._result

            for row in data_source:
                x_val = row.get(x_axis) if isinstance(row, dict) else getattr(row, x_axis, None)
                grouped_data[x_val].append(row)

            formatter_func = getattr(self, '_format_graph_key', lambda k, v: str(v))

            for _, rows in grouped_data.items():
                to_add = self.formulating_raw(rows, format_map, (x_axis, graphs, formatter_func))
                merged = {}
                for item in to_add:
                    merged.update(item)
                final_json.append(merged)
        else:
            data_source = self._listed_result if self._listed_result else self._result
            final_json = self.formulating_raw(data_source, format_map)

        if self.final_limit:
            final_json = final_json[:self.final_limit]

        return final_json

    def _pre_stories(self):
        """Фільтрує self._result за self.stores (store_id__in), якщо список магазинів передано."""
        if self.stores:
            self._result = self._result.filter(store_id__in=self.stores)

    def _pre_statuses(self):
        """Фільтрує self._result за self.statuses або за замовчуванням за Order.Status.COMPLETED."""
        if self.statuses:
            self._result = self._result.filter(status__in=self.statuses)
        else:
            self._result = self._result.filter(status=Order.Status.COMPLETED)

    def _pre_dates(self):
        """Фільтрує self._result через within_dates(start_date, end_date) (якщо end_date is None, використовується timezone.now())."""
        self._result = self._result.within_dates(self.start_date, self.end_date)

    def _post_order_by(self):
        """Сортує self._result за self.orders_by (пропускається, якщо будь-яке поле відсутнє в possible_fields()) або за _standart_order."""
        if self.orders_by:
            base_fields = self.possible_fields()
            for field in self.orders_by:
                if field not in base_fields:
                    return
            self._result = self._result.order_by(*self.orders_by)
        elif hasattr(self, '_standart_order'):
            self._result = self._result.order_by(*self._standart_order)

    def _post_limit(self):
        """Обмежує кількість рядків self._result до self.limit (до матеріалізації у _post_listed_result)."""
        if self.limit and isinstance(self.limit, int) and self.limit > 0:
            self._result = self._result[:self.limit]

    def _pre_group_and_limit(self):
        """Попередньо фільтрує self._result до топ-N значень основного поля групування ('F') згідно з self.group_and_limit до запуску func()."""
        if not hasattr(self, 'group_and_limit') or not self.group_and_limit:
            return

        limit = self.group_and_limit.get('limit')
        group_by = self.group_and_limit.get('group_by', {})
        re_order_by = self.group_and_limit.get('order_by', [])

        if not group_by:
            return

        if isinstance(re_order_by, str):
            re_order_by = [re_order_by]

        values_fields = []
        annotate_fields = {}
        funce = {'Sum': Sum, 'Avg': Avg, 'Count': Count, 'Max': Max, 'Min': Min, 'F': F}

        for field, func in group_by.items():
            if func == 'F':
                values_fields.append(field)
            elif func in funce:
                annotate_fields[f'{field}_{func.lower()}'] = funce[func](field)

        if not values_fields:
            return

        main_group_field = values_fields[0]

        top_qs = self._result.values(main_group_field).annotate(**annotate_fields)

        if re_order_by:
            top_qs = top_qs.order_by(*re_order_by)

        if limit:
            top_qs = top_qs[:limit]

        top_ids = list(top_qs.values_list(main_group_field, flat=True))
        self._result = self._result.filter(**{f"{main_group_field}__in": top_ids})

    @classmethod
    def AnalyzedTable(cls) -> str:
        """Повертає людиночитану назву моделі (cls._table._meta.verbose_name)."""
        return cls._table._meta.verbose_name

    @classmethod
    def possible_fields(cls) -> List[str]:
        """Повертає список імен полів моделі _table разом із додатковими полями _additional_cols."""
        return [f.name for f in cls._table._meta.get_fields()] + cls._additional_cols
