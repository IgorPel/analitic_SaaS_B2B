from django.conf import settings
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path('admin/', admin.site.urls),                        # Адмін-панель Django
    path('business/', include('src.business.urls')),          # Автентифікація, профіль та бізнес-сутності
    path('analytics/', include('src.analytics.urls')),        # Аналітичні метрики, data-range і налаштування дашборду
    path('importers/', include('src.importers.urls')),        # Асинхронний імпорт CSV і вирішення розбіжностей
]

if settings.DEBUG and 'debug_toolbar' in settings.INSTALLED_APPS:
    urlpatterns += [
        path('__debug__/', include('debug_toolbar.urls')),    # Django Debug Toolbar (лише в режимі DEBUG)
    ]
