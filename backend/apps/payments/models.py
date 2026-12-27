"""
Payment models for multiple payment gateways.
Supports: Stripe, EasyPaisa, JazzCash, Cash on Delivery
"""

from django.db import models
from django.conf import settings
import uuid


class Payment(models.Model):
    """Payment record for orders."""
    
    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        PROCESSING = 'processing', 'Processing'
        SUCCEEDED = 'succeeded', 'Succeeded'
        FAILED = 'failed', 'Failed'
        CANCELLED = 'cancelled', 'Cancelled'
        EXPIRED = 'expired', 'Expired'
        PARTIAL_REFUND = 'partial_refund', 'Partially refunded'
        REVIEW = 'review', 'Needs reconciliation'
        REFUNDED = 'refunded', 'Refunded'
    
    class Method(models.TextChoices):
        SAFEPAY = 'safepay', 'Safepay'
        STRIPE = 'stripe', 'Stripe (Card)'
        EASYPAISA = 'easypaisa', 'EasyPaisa'
        JAZZCASH = 'jazzcash', 'JazzCash'
        COD = 'cod', 'Cash on Delivery'

    order = models.OneToOneField(
        'orders.Order',
        on_delete=models.CASCADE,
        related_name='payment'
    )
    method = models.CharField(
        max_length=20,
        choices=Method.choices,
        default=Method.COD
    )
    transaction_id = models.CharField(max_length=255, unique=True, blank=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    currency = models.CharField(max_length=3, default='PKR')
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING
    )
    
    completed_at = models.DateTimeField(null=True, blank=True)
    reconciliation_issue = models.CharField(max_length=160, blank=True)

    # Gateway-specific fields
    gateway_response = models.JSONField(default=dict, blank=True)
    redirect_url = models.URLField(blank=True)
    
    # For manual verification (EasyPaisa/JazzCash)
    customer_phone = models.CharField(max_length=20, blank=True)
    reference_number = models.CharField(max_length=100, blank=True, help_text='Customer-provided transaction reference')
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='verified_payments'
    )
    verified_at = models.DateTimeField(null=True, blank=True)
    
    error_message = models.TextField(blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.method} - {self.transaction_id} - {self.status}"
    
    def save(self, *args, **kwargs):
        if not self.transaction_id:
            self.transaction_id = f"TXN-{uuid.uuid4().hex[:12].upper()}"
        super().save(*args, **kwargs)




class PaymentAttempt(models.Model):
    payment = models.ForeignKey(Payment, related_name='attempts', on_delete=models.PROTECT)
    reference = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    tracker = models.CharField(max_length=100, null=True, unique=True)
    charge_reference = models.CharField(max_length=100, null=True, unique=True)
    status = models.CharField(max_length=20, choices=Payment.Status.choices, default=Payment.Status.PENDING)
    gateway_state = models.CharField(max_length=60, blank=True)
    failure_reason = models.CharField(max_length=160, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    verified_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    initializing = models.BooleanField(default=False)
    initialization_started_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-id']
        indexes = [models.Index(fields=['status', 'verified_at'])]
        constraints = [
            models.UniqueConstraint(
                fields=['payment'], condition=models.Q(initializing=True),
                name='one_initializing_attempt_per_payment',
            ),
        ]


class PaymentEvent(models.Model):
    attempt = models.ForeignKey(PaymentAttempt, related_name='events', on_delete=models.PROTECT)
    event_id = models.CharField(max_length=100, unique=True)
    event_type = models.CharField(max_length=50)
    received_at = models.DateTimeField(auto_now_add=True)
