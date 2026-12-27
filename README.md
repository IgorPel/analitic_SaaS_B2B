# Analitic SaaS B2B

Вебсервіс для B2B-аналітики продажів. Власник бізнесу завантажує каталог товарів та історію продажів у вигляді CSV, платформа асинхронно обробляє файли в Celery, зберігає дані в PostgreSQL, допомагає інтерактивно вирішувати розбіжності імпорту та будує інтерактивні дашборди з конструктора віджетів.

> **Статус:** навчальний / пет-проєкт у активній розробці. Не призначений для продакшену без додаткового налаштування (див. [План розвитку](#план-розвитку)).

---

## Зміст

- [Можливості](#можливості)
- [Технологічний стек](#технологічний-стек)
- [Швидкий старт](#швидкий-старт)
- [Формат CSV](#формат-csv)
- [Архітектура](#архітектура)
- [Ключові інженерні рішення](#ключові-інженерні-рішення)
- [API](#api)
- [Конфігурація віджета](#конфігурація-віджета)
- [Тести та CI](#тести-та-ci)
- [Корисні команди](#корисні-команди)
- [План розвитку](#план-розвитку)

---

## Можливості

- **Автентифікація та мульти-тенантність (`business`).** Реєстрація створює користувача разом із компанією (`Company`), вхід та оновлення токена працюють через `djangorestframework-simplejwt`. Усі запити ізольовані за компанією власника.
- **Асинхронний імпорт CSV (`importers`).** Каталог товарів (`process_warehouse_data`) і продажі (`process_sales_data`) обробляються Celery-задачами пачками по 1000 рядків із відстеженням стану задачі через `ImportTask` (`/importers/check-status/<task_id>/`) та відображенням прогресу в UI.
- **Журнал і інтерактивне вирішення розбіжностей (`ImportIssue`).** Під час імпорту фіксуються конфлікти (`CUSTOMER_MISMATCH`, `STATUS_MISMATCH`, `DATE_MISMATCH`) та невідомі товари (`MISSING_SKU`, автоматично створюються як чернетки). Через панель `ImportIssuesPanel` та форму `IssueResolveForm` користувач може фільтрувати проблеми, порівнювати значення з БД і CSV та атомарно виправляти їх або закривати.
- **Конструктор дашбордів (`WidgetBuilderPage`, `DashboardPage`).** Підтримуються графіки `Line`, `Bar`, `Pie`, `Table`, вибір магазинів, гнучкі часові періоди (`latest_7_days`, `latest_30_days`, `latest_90_days`, `last_*_days`, `all_time`, `custom` на базі `/analytics/data-range/`), збереження конфігурації в `Company.dashboard_preferences` (`JSONField`) та локальне налаштування сітки/масштабу в `localStorage`.
- **Двофазний аналітичний рушій (`BasicAnalytics`).** Спільний базовий клас у `src/analytics/base.py` та окремі модулі метрик у `src/analytics/functions/` із конвеєром `_pre_pipeline` → `func()` → `_post_pipeline` (динамічні фільтри, `group_and_limit`, сортування, заповнення пропусків часових рядів `fill_blank`).
- **Дворівневе кешування з автоматичною інвалідацією.**
  - **Backend:** `RedisCache` (`redis://redis:6379/1`, TTL 15 хв) із per-company версіонуванням ключів (`src/analytics/cache_utils.py`, керується `CACHE_ENABLE`), що автоматично інвалідується після завершення імпорту або вирішення конфліктів `ImportIssue`.
  - **Frontend:** `TanStack Query v5` (`staleTime` і `gcTime` — 5 хв за `VITE_CACHE_ENABLE=True`), кеш `data-range` та автоматична інвалідація після імпорту/виправлення помилок.

---

## Технологічний стек

| Шар | Технології |
| --- | --- |
| Backend | Python 3.11, Django 5.2, Django REST Framework 3.18, `djangorestframework-simplejwt`, `django-cors-headers`, `django-extensions` |
| База даних | PostgreSQL 15 (`psycopg[binary]`, віконні функції та ORM-агрегації) |
| Черги та кеш | Celery 5.7, Redis 7 (`DB 0` — брокер і результати Celery, `DB 1` — Django cache) |
| Сховище файлів | Azure Blob Storage (`django-storages[azure]`, `azure-storage-blob`) із локальним fallback для тестів |
| Frontend | React 19, Vite 8, React Router 7, TanStack Query 5, Axios, Recharts 3 |
| DevOps і якість | Docker, Docker Compose, pgAdmin 4, Ruff, ESLint, Django Debug Toolbar, GitHub Actions CI |

---

## Швидкий старт

**Потрібно:** Docker та Docker Compose.

```bash
# 1. Клонувати репозиторій
git clone https://github.com/IgorPel/analitic_SaaS_B2B.git
cd analitic_SaaS_B2B

# 2. Створити файл змінних оточення
cp .env.example .env
# за потреби відредагуйте значення в .env

# 3. Зібрати та запустити всі сервіси
docker compose up --build

# 4. В іншому терміналі: застосувати міграції
docker compose exec backend python src/manage.py migrate
```

Далі:

1. Відкрийте **http://localhost:5173** і зареєструйтесь (буде створено користувача та компанію).
2. Перейдіть на сторінку завантаження каталогу (`/upload/warehouse`), вкажіть назву магазину та завантажте [`src/analytics/test_data/test_analytics/catalogs/products.csv`](src/analytics/test_data/test_analytics/catalogs/products.csv).
3. На сторінці `/upload/sales` завантажте [`src/analytics/test_data/sales_data.csv`](src/analytics/test_data/sales_data.csv) (15 000 рядків) для того самого магазину.
4. Після завершення задач перегляньте знайдені розбіжності в панелі `ImportIssuesPanel` (унизу дашборду або на сторінці завантаження), відкрийте дашборд (`/`) чи конструктор віджетів (`/builder`).

### Сервіси та порти

| Контейнер | Призначення | Порт |
| --- | --- | --- |
| `frontend` | React-застосунок (Vite dev server) | `5173` |
| `analytics_backend` | Django REST API | `8000` |
| `analytics_db` | PostgreSQL 15 | `5432` |
| `analytics_redis` | Redis 7 (Celery + кеш) | `6379` |
| `analytics_worker` | Celery worker (`src.core`) | — |
| `pgadmin` | Вебінтерфейс БД | `5050` (`PG_EMAIL` / `PG_PASSWORD`) |

> Порти БД і Redis відкриті назовні лише для локальної розробки.

### Змінні оточення (`.env`)

| Змінна | Призначення | Приклад / за замовчуванням |
| --- | --- | --- |
| `SECRET_KEY` | Секретний ключ Django | `your_secret_key_here` |
| `DEBUG` | Режим відладки Django (`True` / `False`) | `False` |
| `ALLOWED_HOSTS` | Дозволені хости через кому | `localhost,127.0.0.1,backend` |
| `CORS_ALLOWED_ORIGINS` | Дозволені Origin для CORS | `http://localhost:5173,http://127.0.0.1:5173` |
| `CACHE_ENABLE` | Увімкнення Redis-кешу (`RedisCache` vs `DummyCache`) | `True` |
| `CACHES` | URL Redis для кешу Django | `redis://redis:6379/1` |
| `CELERY_BROKER_URL` | Брокер Celery | `redis://redis:6379/0` |
| `CELERY_RESULT_BACKEND` | Сховище результатів Celery | `redis://redis:6379/0` |
| `USE_AZURE_STORAGE` | Увімкнення Azure Blob Storage замість локального диска | `True` |
| `AZURE_ACCOUNT_NAME` | Назва Azure Storage Account | `your_azure_account_name_here` |
| `AZURE_ACCOUNT_KEY` | Ключ доступу Azure Storage Account | `your_azure_account_key_here` |
| `AZURE_CONTAINER` | Назва Blob-контейнера для CSV-імпорту | `name_of_your_azure_container_here` |
| `DB`, `DB_USER`, `DB_PASSWORD`, `HOST_DB`, `PORT_DB` | Налаштування PostgreSQL | `analytics_db` / `db:5432` |
| `PG_EMAIL`, `PG_PASSWORD` | Обліковий запис pgAdmin | `admin@example.com` |
| `VITE_API_URL` *(frontend)* | Базовий URL бекенду для Vite | `http://localhost:8000` |
| `VITE_CACHE_ENABLE` *(frontend)* | Клієнтське кешування `TanStack Query` і `dataRange` | `True` |

---

## Формат CSV

**Каталог товарів** (`/importers/upload-store-data/`):

```csv
product_sku,product_name,category_path,price
SKU-1008,test-1008,Electronics > Phones,870.79
```

`category_path` описує ієрархію категорій через `>` (пробіли навколо `>` нормалізуються автоматично); відсутні категорії створюються автоматично.

**Історія продажів** (`/importers/upload-sales-data/`):

```csv
order_id,customer_email,product_sku,quantity,price,order_date,status
ORD-2026-00001,customer@example.com,SKU-1008,8,870.79,2026-07-17,COMPLETED
```

- Один `order_id` може займати кілька рядків (по одному на позицію замовлення).
- Підтримувані статуси: `COMPLETED`, `CANCELED`, `RETURNED`.
- Якщо SKU немає в каталозі, товар створюється як чернетка, а в `ImportIssue` додається запис `MISSING_SKU`. Тому каталог варто завантажувати першим.
- Підтримуються файли `.csv` (регістронезалежна перевірка розширення) у кодуванні UTF-8 / UTF-8-BOM (`utf-8-sig`).

Приклади CSV зберігаються в [`src/analytics/test_data/`](src/analytics/test_data/).

---

## Архітектура

```mermaid
flowchart LR
    U[Користувач] --> F[React + TanStack Query]
    F -->|JWT: /business, /analytics, /importers| B[Django REST API]
    B -->|Читання/запис кешу| RC[(Redis DB 1)]
    B -->|Upload CSV| AZ[(Azure Blob Storage)]
    B -->|Постановка задачі| RB[(Redis DB 0)]
    RB --> W[Celery worker]
    W -->|Читання/видалення CSV| AZ
    W -->|Bulk-запис + інвалідація кешу| P[(PostgreSQL)]
    W -.->|Bump version| RC
    B -->|ORM-агрегації| P
    F -->|Опитування /importers/check-status/| B
```

### Структура репозиторію

```text
analitic_SaaS_B2B/
├── .github/workflows/ci.yml      # GitHub Actions CI (Ruff, Django check/tests, Vite build)
├── docker-compose.yml            # Оркестрація 6 сервісів (backend, db, redis, worker, frontend, pgadmin)
├── Dockerfile                    # Образ для Django API та Celery worker
├── requirements.txt              # Основні Python-залежності
├── requirements-dev.txt          # Інструменти розробки та тестування (ruff, pytest, debug-toolbar)
├── src/
│   ├── core/                     # Налаштування Django, Celery та кореневі URL (/business, /analytics, /importers)
│   ├── business/                 # Домен бізнесу та автентифікація
│   │   ├── models.py             # Company, Store, Category, Product, Customer, Order, OrderItem
│   │   ├── admin.py              # Реєстрація бізнес-моделей в Django Admin
│   │   ├── serializers.py        # RegisterSerializer, UserProfileSerializer
│   │   ├── views.py              # RegisterView, UserProfileAPIView
│   │   ├── urls.py               # /business/auth/*
│   │   └── tests.py              # Тести auth і QuerySet-обмежень
│   ├── analytics/                # Аналітичний рушій та налаштування дашбордів
│   │   ├── base.py               # BasicAnalytics та стратегії заповнення пропусків
│   │   ├── functions/            # Окремі модулі метрик (revenue, ltv, analyze_sales, general_stats, top_products, top_categories, cohort_analyze)
│   │   ├── cache_utils.py        # Версіонований кеш компаній у Redis
│   │   ├── views.py              # Аналітичні ендпоінти, dashboard-preferences, data-range
│   │   ├── serializers.py        # AnalyticsSerializer
│   │   ├── tests.py              # Тести аналітики, кешування та dashboard preferences
│   │   └── test_data/            # Тестові CSV-файли (зокрема sales_data.csv на 15 000 рядків)
│   └── importers/                # Асинхронний імпорт CSV і вирішення помилок
│       ├── models.py             # ImportTask, ImportIssue
│       ├── admin.py              # Адмінка задач і проблем імпорту
│       ├── storage.py            # Хмарне сховище CSV (Azure Blob / default_storage)
│       ├── tasks.py              # Celery-задачі process_warehouse_data та process_sales_data
│       ├── serializers.py        # Валідація файлів, деталі конфліктів, ResolveIssueSerializer
│       ├── views.py              # Upload API, check_task_status, task-issues CRUD/resolve
│       └── tests.py              # Тести імпорту, розв'язання конфліктів, інвалідації кешу та ізоляції
└── frontend/
    ├── Dockerfile                # Образ для React (Vite dev server)
    └── src/
        ├── api/axios.js          # Клієнти businessClient, analyticsClient, importersClient + JWT-інтерсептор
        ├── context/AuthContext.jsx
        ├── pages/                # DashboardPage, UploadPage, LoginPage, RegisterPage
        └── components/
            ├── dashboard/        # WidgetBuilderPage, DashboardWidget, dateRange, графіки (Line, Bar, Pie, Table)
            └── issues/           # ImportIssuesPanel, IssueResolveForm, issuesApi.js
```

### Моделі даних

```mermaid
erDiagram
    USER ||--o{ COMPANY : owns
    COMPANY ||--o{ STORE : has
    COMPANY ||--o{ CATEGORY : has
    COMPANY ||--o{ CUSTOMER : has
    COMPANY ||--o{ IMPORT_TASK : tracks
    STORE ||--o{ IMPORT_TASK : receives
    IMPORT_TASK ||--o{ IMPORT_ISSUE : logs
    CATEGORY ||--o{ CATEGORY : parent
    STORE ||--o{ PRODUCT : sells
    PRODUCT }o--o{ CATEGORY : in
    STORE ||--o{ ORDER : receives
    CUSTOMER ||--o{ ORDER : places
    ORDER ||--o{ ORDER_ITEM : contains
    PRODUCT ||--o{ ORDER_ITEM : sold_as
```

- **`business`**:
  - `Company` зберігає `dashboard_preferences` (JSON із конфігурацією віджетів).
  - `Order` має статуси `CM` (Completed), `CN` (Canceled), `RT` (Returned) і унікальність `(store, order_id)`.
  - `Category` підтримує вкладену ієрархію через `parent`.
- **`importers`**:
  - `ImportTask` фіксує кожне завантаження за унікальним `task_id` (`PR`, `SU`, `RT`, `FA`) і `total_rows`.
  - `ImportIssue` прив'язаний до `ImportTask` і зберігає `type`, `object_id`, `row_number` та `raw_data` (`JSONField`).

---

## Ключові інженерні рішення

1. **Модульний поділ на 3 застосунки (`business` / `analytics` / `importers`).** Доменні сутності й автентифікація винесені в `src/business/`, імпорт і аудит файлів — у `src/importers/`, аналітичні обчислення — у `src/analytics/`. Перенесення таблиць у БД (`analytics_*` → `business_*`) виконано через `SeparateDatabaseAndState` і `AlterModelTable` без втрати існуючих даних.
2. **Двофазний аналітичний конвеєр (`BasicAnalytics`).** Усі метрики винесені в окремі файли в `src/analytics/functions/` та успадковуються від спільного базового класу в `src/analytics/base.py`:
   - `_pre_pipeline`: фільтрація за магазинами (`stores_id`), статусами замовлень та діапазоном дат.
   - `func()`: логіка конкретної метрики (наприклад, віконні функції `Window(expression=Sum(...), partition_by=...)` для накопичувального LTV).
   - `_post_pipeline`: динамічне групування (`_post_group_and_limit`), сортування та заповнення пропусків у часових рядах (`_post_fill_gaps` зі стратегіями `DefaultValue` та `DefaultValueLeft`).
3. **Відмовостійкий імпорт і вирішення розбіжностей (`ImportTask` + `ImportIssue`).** Помилка в одному рядку CSV не зупиняє завантаження: невідомі SKU створюються як чернетки (`MISSING_SKU`), а конфлікти замовлень (`CUSTOMER_MISMATCH`, `STATUS_MISMATCH`, `DATE_MISMATCH`) логуються та розв'язуються користувачем в інтерфейсі з атомарним оновленням сутностей БД.
4. **Версіоноване per-company кешування в Redis.** Ключі аналітики формуються за версією компанії (`analytics:<company_id>:v<version>:<metric>:<hash>`), тому будь-який новий імпорт або виправлення `ImportIssue` миттєво інвалідує кеш лише цієї компанії без глобального `FLUSHDB` і без зачіпання інших тенантів.

---

## API

На фронтенді в `frontend/src/api/axios.js` налаштовані окремі Axios-клієнти для кожного префікса (`businessClient`, `analyticsClient`, `importersClient`). Усі ендпоінти, крім реєстрації та входу, вимагають заголовок `Authorization: Bearer <access_token>`.

### Бізнес та автентифікація (`/business/`)

| Метод | Ендпоінт | Опис |
| --- | --- | --- |
| `POST` | `/business/auth/register/` | Реєстрація користувача разом із компанією (`username`, `password`, `email`, `company_name`) |
| `POST` | `/business/auth/login/` | Отримання пари JWT-токенів (`access`, `refresh`) |
| `POST` | `/business/auth/token/refresh/` | Оновлення `access`-токена |
| `GET` | `/business/auth/me/` | Профіль користувача, компанія та список магазинів |

### Імпорт даних і конфлікти (`/importers/`)

| Метод | Ендпоінт | Опис |
| --- | --- | --- |
| `POST` | `/importers/upload-store-data/` | Завантаження каталогу (`multipart`: `file`, `store_name`), повертає `task_id` |
| `POST` | `/importers/upload-sales-data/` | Завантаження продажів (`multipart`: `file`, `store_name`), повертає `task_id` |
| `GET` | `/importers/check-status/<task_id>/` | Статус і прогрес Celery-задачі (з перевіркою компанії) |
| `GET` | `/importers/task-issues/` | Згрупований за об'єктами список проблем (фільтри: `tasks_id`, `search`, `entity_type`, `issue_type`, `page`, `page_size`) |
| `GET` | `/importers/task-issues/object/` | Деталі конфлікту конкретного об'єкта (значення з БД + варіанти з CSV + доступні категорії/статуси) |
| `GET` | `/importers/task-issues/<issue_id>/` | Деталі окремого запису `ImportIssue` |
| `POST` | `/importers/task-issues/resolve/` | Застосування обраних/відредагованих значень у БД, видалення проблем та інвалідація кешу |

### Аналітика та дашборди (`/analytics/`)

| Метод | Ендпоінт | Опис |
| --- | --- | --- |
| `GET` | `/analytics/revenue/` | Виторг по днях (`TruncDay` + `Sum`) |
| `GET` | `/analytics/ltv/` | Накопичувальний виторг по клієнтах (`Window(Sum)` з `partition_by`) |
| `GET` | `/analytics/top-categories/` | Виторг за категоріями товарів |
| `GET` | `/analytics/top-products/` | Топ товарів за продажами |
| `GET` | `/analytics/general-stats/` | Загальні показники: виторг, кількість замовлень, середній чек |
| `GET` | `/analytics/analyze-sales/` | Продажі товару за цінами (аналіз цінової еластичності) |
| `GET` | `/analytics/data-range/` | Доступний діапазон дат (`min_date`, `max_date`) за компанією/магазинами |
| `GET` | `/analytics/dashboard-preferences/` | Список віджетів поточної компанії |
| `POST` | `/analytics/dashboard-preferences/` | Додати новий віджет |
| `PATCH` | `/analytics/dashboard-preferences/` | Оновити весь масив конфігурацій віджетів |
| `DELETE` | `/analytics/dashboard-preferences/<widget_id>/` | Видалити віджет за ID (або через `?id=...`) |

**Спільні параметри аналітичних `GET`-запитів:** `start_date`, `end_date` (за замовчуванням останні 30 днів), `stores_id` (список UUID), `statuses`, `product_id`, `top`, `limits`, `formation`, `fields`, `orders_by`, `group_and_limit` (JSON), `fill_blank` (JSON), `unique_dates`, `graphs`, `x_axis`. За замовчуванням враховуються лише завершені замовлення (`CM`).

---

## Конфігурація віджета

Фронтенд формує та зберігає в `Company.dashboard_preferences` об'єкти такого вигляду:

```json
{
  "id": "d9b2d63d-4c3a-412f-9871-34f8a2b5e7d9",
  "func": "top_products",
  "para": {
    "date_range": { "start": "2026-07-01", "end": "2026-07-15" },
    "group_and_limit": {
      "limit": 10,
      "group_by": { "product__name": "F", "quantity": "Sum" },
      "order_by": ["-quantity_sum"]
    }
  },
  "chart": {
    "type": "Table",
    "x_axis": "product__name",
    "y_axis": "quantity_sum"
  },
  "stores": ["6a2d045a-25ad-442a-afd6-347168c9c535"]
}
```

У `group_by` значення `"F"` означає поле групування, а `Sum`, `Avg`, `Count`, `Max`, `Min` додають агрегацію з іменем `<поле>_<функція>`.

---

## Тести та CI

У репозиторії налаштований тестовий набір із 33 тестів у `src.business`, `src.analytics` та `src.importers` (під час тестів `CELERY_TASK_ALWAYS_EAGER=True`):

- `src.business`: реєстрація, JWT-автентифікація, `/business/auth/me/`, фільтри `within_dates()` і обмеження `unique_order_per_store`.
- `src.analytics`: інтеграція імпорту з аналітичними метриками (`Revenue`, `LTV`, `AnalyzeSales`, `CohortAnalyze`, `fill_gaps`), `dashboard-preferences` і версіонований кеш Redis.
- `src.importers`: парсинг каталогу та продажів, генерація `ImportIssue`, API перегляду та вирішення конфліктів, ізоляція `check_task_status` і мультитенантність.

```bash
# Повний прогін Django-тестів (як у CI)
docker compose exec -e PYTHONPATH=. -e DJANGO_SETTINGS_MODULE=src.core.settings backend python src/manage.py test src.business src.analytics src.importers -v 2

# Лінтинг бекенду та перевірка міграцій
docker compose exec backend ruff check src
docker compose exec backend python src/manage.py check
docker compose exec backend python src/manage.py makemigrations --check --dry-run

# Лінтинг і продакшен-збірка фронтенду (локально в frontend/)
npm run lint
npm run build
```

Workflow [`.github/workflows/ci.yml`](.github/workflows/ci.yml) на кожен `push` і `pull_request` у `main`/`develop` автоматично запускає `ruff check`, `manage.py check`, `makemigrations --check --dry-run`, усі тести Django з PostgreSQL і Redis сервісами, а також `npm run build` для фронтенду.

---

## Корисні команди

```bash
# Створення та застосування міграцій
docker compose exec backend python src/manage.py makemigrations
docker compose exec backend python src/manage.py migrate

# Перегляд стану міграцій
docker compose exec backend python src/manage.py showmigrations

# Логи бекенду та воркера
docker compose logs backend -f --tail=0
docker compose logs worker -f --tail=30

# Перезапуск Celery-воркера після змін у src/importers/tasks.py
docker compose restart worker
```

---

## План розвитку

- **Когортний аналіз у API та UI:** відкриття публічного ендпоінта для реалізованого класу `CohortAnalyze` та додавання візуалізації Heatmap на фронтенді.
- **Автоматичне оновлення JWT:** додати response-інтерсептор у `frontend/src/api/axios.js`, який перехоплюватиме `401` і прозоро оновлюватиме `access_token` через `/business/auth/token/refresh/`.
- **Керування організацією та ролями:** підтримка кількох користувачів у межах `Company` (RBAC) і CRUD-інтерфейс для магазинів, категорій та товарів.
- **Гігієна фронтенду:** прибрати застарілий прототип `frontend/src/components/WeatherChart.jsx` та виправити наявні ESLint-попередження/помилки в `AuthContext.jsx`, `LoginPage.jsx` і `WidgetBuilderPage.jsx`.
- **Продакшен-конфігурація:** винесення фронтенду на Nginx, запуск Django під Gunicorn та закриття зовнішніх портів БД/Redis.
