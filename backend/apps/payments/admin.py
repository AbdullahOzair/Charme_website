from django.contrib import admin

from .models import Payment, PaymentAttempt, PaymentEvent


class AuditAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Payment)
class PaymentAdmin(AuditAdmin):
    list_display = ['transaction_id', 'order', 'method', 'amount', 'status',
                    'verified_at', 'completed_at', 'reconciliation_issue']
    list_filter = ['status', 'method', 'created_at']
    search_fields = ['transaction_id', 'order__order_number', 'attempts__tracker']
    list_select_related = ('order',)
    exclude = ['gateway_response', 'redirect_url']
    ordering = ['-created_at']


@admin.register(PaymentAttempt)
class AttemptAdmin(AuditAdmin):
    list_display = ['reference', 'payment', 'tracker', 'status', 'gateway_state',
                    'verified_at', 'completed_at', 'failure_reason']
    search_fields = ['reference', 'tracker', 'payment__order__order_number', 'charge_reference']
    list_filter = ['status', 'created_at']
    list_select_related = ('payment',)


@admin.register(PaymentEvent)
class EventAdmin(AuditAdmin):
    list_display = ['event_id', 'event_type', 'attempt', 'received_at']
    search_fields = ['event_id', 'attempt__tracker']
    list_filter = ['event_type']
