"""
Admin configuration for Cart and Orders.
"""

from django.contrib import admin
from .models import Cart, CartItem, Order, OrderItem


class CartItemInline(admin.TabularInline):
    model = CartItem
    extra = 0
    readonly_fields = ('subtotal',)


@admin.register(Cart)
class CartAdmin(admin.ModelAdmin):
    list_display = ('id', 'user', 'total_items', 'total_price', 'updated_at')
    list_filter = ('updated_at',)
    search_fields = ('user__email',)
    inlines = [CartItemInline]


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    fields = ('product', 'product_name', 'product_price', 'quantity', 'subtotal', 'customization', 'inventory')
    readonly_fields = fields
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ('order_number', 'user', 'status', 'total', 'created_at')
    list_filter = ('status', 'created_at')
    search_fields = ('order_number', 'user__email', 'shipping_name')
    readonly_fields = ('order_number', 'user', 'subtotal', 'shipping_cost', 'total', 'discount',
                       'coupon_code', 'created_at', 'updated_at', 'reserved_until', 'released_at',
                       'shipping_name', 'shipping_address', 'shipping_city', 'shipping_phone',
                       'customer_email', 'notes')
    inlines = [OrderItemInline]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_readonly_fields(self, request, obj=None):
        if obj and (not hasattr(obj, 'payment') or obj.payment.reconciliation_issue
                    or (obj.payment.method != 'cod' and obj.payment.status != 'succeeded')):
            return self.readonly_fields + ('status',)
        return self.readonly_fields

    def formfield_for_choice_field(self, db_field, request, **kwargs):
        if db_field.name == 'status':
            kwargs['choices'] = [(value, label) for value, label in Order.Status.choices
                                 if value not in (Order.Status.PAID, Order.Status.CANCELLED)]
        return super().formfield_for_choice_field(db_field, request, **kwargs)

    fieldsets = (
        ('Order Info', {
            'fields': ('order_number', 'user', 'status')
        }),
        ('Shipping', {
            'fields': ('shipping_name', 'shipping_address', 'shipping_city', 'shipping_phone', 'customer_email')
        }),
        ('Totals', {
            'fields': ('subtotal', 'shipping_cost', 'discount', 'coupon_code', 'total')
        }),
        ('Notes', {
            'fields': ('notes',)
        }),
        ('Timestamps', {
            'fields': ('created_at', 'updated_at', 'reserved_until', 'released_at'),
            'classes': ('collapse',)
        }),
    )

