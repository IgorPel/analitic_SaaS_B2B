from django.urls import path
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from .views import RegisterView, UserProfileAPIView

urlpatterns = [
    path('auth/login/', TokenObtainPairView.as_view(), name='token_obtain_pair'),     # POST: видача пари JWT-токенів (access, refresh)
    path('auth/token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),    # POST: оновлення access-токена за refresh-токеном
    path('auth/register/', RegisterView.as_view(), name='register'),                  # POST: реєстрація користувача та створення компанії
    path('auth/me/', UserProfileAPIView.as_view(), name='me'),                        # GET: профіль поточного користувача, компанії та магазинів
]
