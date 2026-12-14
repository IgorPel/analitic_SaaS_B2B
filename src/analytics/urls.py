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
    path('ltv/', LTVChartAPIView.as_view(), name='ltv'),
    path('revenue/', RevenueChartAPIView.as_view(), name='revenue'),
    path('analyze-sales/', AnalyzeSalesAPIView.as_view(), name='analyze-sales'),
    path('general-stats/', GeneralStatsAPIView.as_view(), name='general-stats'),
    path('top-products/', TopProducts.as_view(), name='top-products'),
    path('top-categories/', TopCategories.as_view(), name='top-categories'),
    path('dashboard-preferences/', DashboardPreferencesAPIView.as_view(), name='dashboard-preferences'),
    path('dashboard-preferences/<str:widget_id>/', DashboardPreferencesAPIView.as_view(), name='dashboard-preferences-detail'),
    path('data-range/', DataRangeAPIView.as_view(), name='data-range'),
]
