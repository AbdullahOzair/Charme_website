from django.db import models
from decimal import Decimal


class StoreSettings(models.Model):
    """
    Singleton model for store-wide settings.
    Admin can configure shipping costs and thresholds here.
    """
    # Shipping settings
    shipping_cost = models.DecimalField(
        max_digits=10, 
        decimal_places=2, 
        default=Decimal('200.00'),
        help_text="Standard shipping cost (in Rs.)"
    )
    free_shipping_threshold = models.DecimalField(
        max_digits=10, 
        decimal_places=2, 
        default=Decimal('2000.00'),
        help_text="Order amount above which shipping is free"
    )
    express_shipping_cost = models.DecimalField(
        max_digits=10, 
        decimal_places=2, 
        default=Decimal('400.00'),
        help_text="Express shipping cost (in Rs.)"
    )
    
    # Tax settings
    tax_rate = models.DecimalField(
        max_digits=5, 
        decimal_places=2, 
        default=Decimal('0.00'),
        help_text="Tax rate as percentage (e.g., 5.00 for 5%)"
    )
    
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        verbose_name = 'Store Settings'
        verbose_name_plural = 'Store Settings'
    
    def __str__(self):
        return "Store Settings"
    
    def save(self, *args, **kwargs):
        # Ensure only one instance exists
        self.pk = 1
        super().save(*args, **kwargs)
    
    @classmethod
    def get_settings(cls):
        """Get or create the singleton settings instance."""
        obj, created = cls.objects.get_or_create(pk=1)
        return obj


class ContactMessage(models.Model):
    """Model for storing contact form submissions"""
    
    STATUS_CHOICES = [
        ('new', 'New'),
        ('read', 'Read'),
        ('in_progress', 'In Progress'),
        ('replied', 'Replied'),
        ('resolved', 'Resolved'),
        ('spam', 'Spam'),
        ('archived', 'Archived'),
    ]

    class InquiryType(models.TextChoices):
        GENERAL = 'general', 'General Inquiry'
        CUSTOM = 'custom', 'Custom Bracelet Design'
        PRODUCT = 'product', 'Product Information'
        ORDER = 'order', 'Order Status'
        SHIPPING = 'shipping', 'Shipping & Delivery'
        RETURNS = 'returns', 'Returns & Exchanges'
        COLLABORATION = 'collaboration', 'Collaboration'
        OTHER = 'other', 'Other'

    class Notification(models.TextChoices):
        PENDING = 'pending', 'Pending'
        SENT = 'sent', 'Accepted by provider'
        FAILED = 'failed', 'Failed'
        LEGACY = 'legacy', 'Legacy record'

    reference = models.UUIDField(unique=True, null=True, editable=False)
    phone = models.CharField(max_length=32, blank=True)
    order_number = models.CharField(max_length=100, blank=True)
    inquiry_type = models.CharField(max_length=20, choices=InquiryType.choices, default=InquiryType.GENERAL)
    email_notification_status = models.CharField(
        max_length=12, choices=Notification.choices, default=Notification.LEGACY,
    )
    
    name = models.CharField(max_length=255)
    email = models.EmailField()
    subject = models.CharField(max_length=500, blank=True)
    message = models.TextField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='new')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    admin_notes = models.TextField(blank=True, null=True, help_text="Internal notes (not visible to user)")
    
    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Customer Inquiry'
        verbose_name_plural = 'Customer Inquiries'
        indexes = [models.Index(fields=['email', 'created_at'], name='contact_email_created_idx')]
    
    def __str__(self):
        return f"{self.name} - {self.subject} ({self.get_status_display()})"
    
    @property
    def is_new(self):
        return self.status == 'new'


class ContactRateLimit(models.Model):
    """Shared counters for the public endpoint, keyed by a digest of the peer or email."""
    key = models.CharField(max_length=64, primary_key=True)
    expires_at = models.DateTimeField(db_index=True)
    count = models.PositiveIntegerField(default=0)


class EmailNotification(models.Model):
    """One durable claim per event. Keep addresses, message bodies and images out of the ledger."""
    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        ACCEPTED = 'accepted', 'Accepted by provider'
        FAILED = 'failed', 'Failed'

    event_key = models.CharField(max_length=120, unique=True)
    kind = models.CharField(max_length=48)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    provider_id = models.CharField(max_length=128, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    error_code = models.CharField(max_length=64, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.event_key
