from django.contrib import admin

from .models import Category, Company, Customer, Order, OrderItem, Product, Store


@admin.register(Company)
class CompanyAdmin(admin.ModelAdmin):
    list_display = ('id', 'name', 'owner', 'created')
    search_fields = ('name', 'owner__username')


@admin.register(Store)
class StoreAdmin(admin.ModelAdmin):
    list_display = ('id', 'name', 'company', 'currency')
    list_filter = ('currency', 'company')
    search_fields = ('name',)


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ('id', 'name', 'parent', 'company')
    list_filter = ('company',)
    search_fields = ('name',)


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ('id', 'sku', 'name', 'store', 'current_price')
    list_filter = ('store',)
    search_fields = ('sku', 'name')


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ('id', 'email', 'company', 'created')
    list_filter = ('company',)
    search_fields = ('email',)


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ('id', 'order_id', 'store', 'customer', 'total_price', 'status', 'order_date')
    list_filter = ('status', 'store')
    search_fields = ('order_id', 'customer__email')


@admin.register(OrderItem)
class OrderItemAdmin(admin.ModelAdmin):
    list_display = ('id', 'order', 'product', 'quantity', 'price_at_purchase')
    search_fields = ('order__order_id', 'product__sku', 'product__name')
