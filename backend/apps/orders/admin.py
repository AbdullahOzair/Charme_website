"""
Admin configuration for Cart and Orders.
"""

from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.template.loader import render_to_string
from django.urls import path

from .inspection import inspection
from .media import media_response
from .legacy import legacy_preview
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


class OrderItemInline(admin.StackedInline):
    model = OrderItem
    extra = 0
    fields = ('details',)
    readonly_fields = fields
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False

    @admin.display(description='Ordered item')
    def details(self, obj):
        if not obj.pk:
            return ''
        return render_to_string('admin/orders/item.html', inspection(obj))

    class Media:
        js = ('orders/inspection.js',)
        css = {'all': ('orders/inspection.css',)}


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ('order_number', 'user', 'status', 'total', 'created_at')
    list_filter = ('status', 'created_at')
    search_fields = ('order_number', 'user__email', 'shipping_name')
    readonly_fields = ('order_number', 'user', 'payment_details', 'subtotal', 'shipping_cost', 'total', 'discount',
                       'coupon_code', 'created_at', 'updated_at', 'reserved_until', 'released_at',
                       'shipping_name', 'shipping_address', 'shipping_city', 'shipping_phone',
                       'customer_email', 'notes')
    inlines = [OrderItemInline]

    def get_urls(self):
        return [path('item/<int:pk>/saved-preview/', self.admin_site.admin_view(self.saved_preview),
                     name='orders_legacy_preview'),
                path('item/<int:pk>/media/<int:index>.<str:extension>',
                     self.admin_site.admin_view(self.item_media), name='orders_order_media')] + super().get_urls()

    def permitted_item(self, request, pk):
        item = get_object_or_404(OrderItem.objects.select_related('order'), pk=pk)
        if not self.has_view_or_change_permission(request, item.order):
            raise PermissionDenied
        return item

    def saved_preview(self, request, pk):
        return legacy_preview(self.permitted_item(request, pk))

    def item_media(self, request, pk, index, extension):
        item = self.permitted_item(request, pk)
        files = inspection(item)['files']
        if index >= len(files) or not files[index].endswith('.' + extension):
            raise Http404
        return media_response(files[index])

    @admin.display(description='Payment')
    def payment_details(self, obj):
        if not hasattr(obj, 'payment'):
            return 'No payment recorded'
        payment = obj.payment
        method = 'Raast' if payment.gateway_response.get('intent') == 'RAAST' else payment.get_method_display()
        return f'{method} / {payment.get_status_display()} / Rs. {payment.amount}'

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
            'fields': ('order_number', 'user', 'status', 'payment_details')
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

