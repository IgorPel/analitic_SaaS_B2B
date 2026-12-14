from django.contrib.auth.models import User
from django.db import transaction
from rest_framework import serializers

from .models import Company, Store


class RegisterSerializer(serializers.Serializer):
    username = serializers.CharField(required=True)
    password = serializers.CharField(write_only=True, required=True)
    email = serializers.EmailField(allow_blank=True, required=False, default='')
    company_name = serializers.CharField(required=True, write_only=True)

    def validate_username(self, value):
        if User.objects.filter(username=value).exists():
            raise serializers.ValidationError("Username is already taken.")

        return value

    def validate_email(self, value):
        if value and User.objects.filter(email=value).exists():
            raise serializers.ValidationError("Email is already taken.")

        return value

    def validate_company_name(self, value):
        clean_name = value.strip()
        if len(clean_name) == 0:
            raise serializers.ValidationError("Company name cannot be empty.")

        return clean_name

    def create(self, validated_data):
        company_name = validated_data.pop('company_name')
        password = validated_data.pop('password')
        email = validated_data.pop('email')

        with transaction.atomic():
            user = User.objects.create_user(
                username=validated_data['username'],
                password=password,
                email=email
            )
            Company.objects.create(
                name=company_name,
                owner=user
            )
        return user


class UserProfileSerializer(serializers.ModelSerializer):
    company_id = serializers.SerializerMethodField()
    company_name = serializers.SerializerMethodField()
    stores = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ['id', 'username', 'email', 'company_id', 'company_name', 'stores']

    def get_company_id(self, obj):
        company = obj.companies.first()
        return str(company.id) if company else None

    def get_company_name(self, obj):
        company = obj.companies.first()
        return company.name if company else None

    def get_stores(self, obj):
        company = obj.companies.first()
        if not company:
            return []

        stores = Store.objects.filter(company=company)
        return [{"id": str(s.id), "name": s.name} for s in stores]
