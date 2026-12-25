from django.urls import path

from .views import (
    AnalyzeSalesAPIView,
    DashboardPreferencesAPIView,
    DataRangeAPIView,
    GeneralStatsAPIView,
    LTVChartAPIView,
    RevenueChartAPIView,
    TopCategories,
    TopProducts,
)

urlpatterns = [
    path('ltv/', LTVChartAPIView.as_view(), name='ltv'),                                                      # GET: накопичувальний дохід на клієнта (LTV)
    path('revenue/', RevenueChartAPIView.as_view(), name='revenue'),                                          # GET: щоденний виторг за замовленнями
    path('analyze-sales/', AnalyzeSalesAPIView.as_view(), name='analyze-sales'),                              # GET: продажі товарів у розрізі ціни покупки
    path('general-stats/', GeneralStatsAPIView.as_view(), name='general-stats'),                              # GET: загальна статистика (виторг, замовлення, середній чек)
    path('top-products/', TopProducts.as_view(), name='top-products'),                                        # GET: рейтинг товарів за сумою продажів
    path('top-categories/', TopCategories.as_view(), name='top-categories'),                                  # GET: рейтинг категорій за виторгом
    path('dashboard-preferences/', DashboardPreferencesAPIView.as_view(), name='dashboard-preferences'),      # GET/POST/PATCH/DELETE: віджети дашборду компанії
    path('dashboard-preferences/<str:widget_id>/', DashboardPreferencesAPIView.as_view(), name='dashboard-preferences-detail'),  # DELETE: видалення віджета за ID
    path('data-range/', DataRangeAPIView.as_view(), name='data-range'),                                       # GET: мінімальна та максимальна дати замовлень
]
