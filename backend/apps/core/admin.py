import re
from urllib.parse import quote

from django.contrib import admin
from django.utils.html import format_html
from .models import ContactMessage, EmailNotification, StoreSettings


@admin.register(EmailNotification)
class EmailNotificationAdmin(admin.ModelAdmin):
    list_display = ('kind', 'event_key', 'status', 'attempts', 'created_at')
    list_filter = ('kind', 'status')
    search_fields = ('event_key', 'provider_id')
    readonly_fields = ('kind', 'event_key', 'status', 'provider_id', 'attempts',
                       'error_code', 'created_at', 'updated_at')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(StoreSettings)
class StoreSettingsAdmin(admin.ModelAdmin):
    """Admin for store-wide settings."""
    list_display = ['__str__', 'shipping_cost', 'free_shipping_threshold', 'tax_rate', 'updated_at']
    
    fieldsets = (
        ('Shipping Settings', {
            'fields': ('shipping_cost', 'free_shipping_threshold', 'express_shipping_cost'),
            'description': 'Configure shipping costs. Orders above free shipping threshold get free standard shipping.'
        }),
        ('Tax Settings', {
            'fields': ('tax_rate',),
            'description': 'Tax rate applied to orders (set to 0 for no tax).'
        }),
    )
    
    def has_add_permission(self, request):
        # Only allow one instance
        return not StoreSettings.objects.exists()
    
    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ContactMessage)
class ContactMessageAdmin(admin.ModelAdmin):
    list_display = ['name', 'email', 'inquiry_type', 'order_number', 'status_badge',
                    'email_notification_status', 'created_at']
    list_filter = ['inquiry_type', 'status', 'email_notification_status', 'created_at']
    search_fields = ['name', 'email', 'order_number', 'subject', 'message', 'reference']
    readonly_fields = ['name', 'email', 'phone', 'reply_links', 'inquiry_type', 'order_number',
                       'reference', 'subject', 'message', 'created_at', 'updated_at', 'email_notification_status']
    list_per_page = 25
    date_hierarchy = 'created_at'
    
    fieldsets = (
        ('Message Information', {
            'fields': ('reference', 'name', 'email', 'phone', 'reply_links', 'inquiry_type',
                       'order_number', 'subject', 'message', 'created_at', 'email_notification_status')
        }),
        ('Status & Notes', {
            'fields': ('status', 'admin_notes', 'updated_at')
        }),
    )
    
    def has_add_permission(self, request):
        return False

    @admin.display(description='Reply')
    def reply_links(self, obj):
        email = format_html('<a href="mailto:{}">Email customer</a>', quote(obj.email, safe='@'))
        digits = re.sub(r'[^0-9]', '', obj.phone)
        if digits.startswith('03') and len(digits) == 11:
            digits = '92' + digits[1:]
        elif not obj.phone.startswith('+') and not digits.startswith('92'):
            return email
        return format_html('{} &nbsp; <a href="https://wa.me/{}" rel="noopener noreferrer" target="_blank">WhatsApp</a>',
                           email, digits)

    def status_badge(self, obj):
        colors = {
            'new': '#ef4444',  # red
            'read': '#f59e0b',  # amber
            'in_progress': '#713b4b',
            'resolved': '#047857',
            'spam': '#9f1239',
            'replied': '#10b981',  # green
            'archived': '#6b7280',  # gray
        }
        color = colors.get(obj.status, '#6b7280')
        return format_html(
            '<span style="background-color: {}; color: white; padding: 3px 10px; border-radius: 3px; font-size: 11px; font-weight: 600;">{}</span>',
            color,
            obj.get_status_display()
        )
    status_badge.short_description = 'Status'
    
    actions = ['mark_as_read', 'mark_as_replied', 'mark_as_archived']
    
    def mark_as_read(self, request, queryset):
        updated = queryset.update(status='read')
        self.message_user(request, f'{updated} message(s) marked as read.')
    mark_as_read.short_description = 'Mark selected as Read'
    
    def mark_as_replied(self, request, queryset):
        updated = queryset.update(status='replied')
        self.message_user(request, f'{updated} message(s) marked as replied.')
    mark_as_replied.short_description = 'Mark selected as Replied'
    
    def mark_as_archived(self, request, queryset):
        updated = queryset.update(status='archived')
        self.message_user(request, f'{updated} message(s) archived.')
    mark_as_archived.short_description = 'Archive selected messages'
