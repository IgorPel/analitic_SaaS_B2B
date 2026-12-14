from datetime import UTC, datetime, timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.db import IntegrityError
from django.urls import reverse
from rest_framework.test import APITestCase

from .models import Category, Company, Customer, Order, OrderItem, Product, Store


class BusinessAuthAPITest(APITestCase):
    def test_register_creates_user_and_company_and_rejects_duplicate(self):
        register_url = reverse('register')
        payload = {
            'username': 'biz_user',
            'password': 'StrongPassword123!',
            'email': 'biz@example.com',
            'company_name': 'Acme Corp',
        }
        res = self.client.post(register_url, payload, format='json')
        self.assertEqual(res.status_code, 201, res.data)
        user = User.objects.get(username='biz_user')
        self.assertTrue(Company.objects.filter(name='Acme Corp', owner=user).exists())

        dup_res = self.client.post(register_url, payload, format='json')
        self.assertEqual(dup_res.status_code, 400)

    def test_login_and_me_profile(self):
        user = User.objects.create_user(username='owner1', email='owner1@test.com', password='secret12345')
        company = Company.objects.create(name='Storehouse Ltd', owner=user)
        store = Store.objects.create(name='Main Shop', company=company)

        me_url = reverse('me')
        unauth_res = self.client.get(me_url)
        self.assertEqual(unauth_res.status_code, 401)

        login_res = self.client.post(
            reverse('token_obtain_pair'),
            {'username': 'owner1', 'password': 'secret12345'},
            format='json',
        )
        self.assertEqual(login_res.status_code, 200, login_res.data)
        self.assertIn('access', login_res.data)
        self.assertIn('refresh', login_res.data)

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {login_res.data['access']}")
        me_res = self.client.get(me_url)
        self.assertEqual(me_res.status_code, 200, me_res.data)
        self.assertEqual(me_res.data['username'], 'owner1')
        self.assertEqual(me_res.data['company_id'], str(company.id))
        self.assertEqual(me_res.data['company_name'], 'Storehouse Ltd')
        self.assertEqual(me_res.data['stores'], [{'id': str(store.id), 'name': 'Main Shop'}])


class BusinessModelsQuerySetTest(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='model_user', password='password123')
        self.company = Company.objects.create(name='Model Co', owner=self.user)
        self.store = Store.objects.create(name='Shop 1', company=self.company)
        self.category = Category.objects.create(name='Tech', company=self.company)
        self.product = Product.objects.create(
            name='Laptop',
            sku='SKU-LAP-1',
            store=self.store,
            current_price=Decimal('1500.00'),
        )
        self.product.category.add(self.category)
        self.customer = Customer.objects.create(email='buyer@test.com', company=self.company)

    def test_within_dates_and_unique_order_per_store(self):
        d1 = datetime(2026, 7, 1, 10, 0, tzinfo=UTC)
        d2 = datetime(2026, 7, 15, 10, 0, tzinfo=UTC)

        o1 = Order.objects.create(
            order_id='ORD-1',
            customer=self.customer,
            store=self.store,
            total_price=Decimal('1500.00'),
            order_date=d1,
        )
        o2 = Order.objects.create(
            order_id='ORD-2',
            customer=self.customer,
            store=self.store,
            total_price=Decimal('3000.00'),
            order_date=d2,
        )
        OrderItem.objects.create(order=o1, product=self.product, quantity=1, price_at_purchase=Decimal('1500.00'))
        OrderItem.objects.create(order=o2, product=self.product, quantity=2, price_at_purchase=Decimal('1500.00'))

        filtered_orders = Order.objects.within_dates(
            start_date=d2 - timedelta(days=2),
            end_date=d2 + timedelta(days=1),
        )
        self.assertEqual(list(filtered_orders), [o2])

        filtered_items = OrderItem.objects.within_dates(
            start_date=d1 - timedelta(days=1),
            end_date=d1 + timedelta(days=1),
        )
        self.assertEqual(filtered_items.count(), 1)
        self.assertEqual(filtered_items.first().order_id, o1.id)

        with self.assertRaises(IntegrityError):
            Order.objects.create(
                order_id='ORD-1',
                customer=self.customer,
                store=self.store,
                total_price=Decimal('10.00'),
                order_date=d2,
            )
