from django.contrib.auth.models import User
from rest_framework import generics
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .serializers import RegisterSerializer, UserProfileSerializer


class RegisterView(generics.CreateAPIView):
    """POST /business/auth/register/ — публічна реєстрація користувача разом зі створенням його компанії.

    Доступ: AllowAny.
    Тіло запиту (JSON): username, password, company_name, email (необов'язково).
    Відповіді: 201 Created при успішному створенні User і Company; 400 Bad Request при помилках валідації.
    """

    queryset = User.objects.all()
    permission_classes = (AllowAny,)
    serializer_class = RegisterSerializer


class UserProfileAPIView(APIView):
    """GET /business/auth/me/ — отримання профілю поточного автентифікованого користувача."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        """Повертає id, username, email, company_id, company_name та список магазинів (stores) компанії."""
        serializer = UserProfileSerializer(request.user)
        return Response(serializer.data)
