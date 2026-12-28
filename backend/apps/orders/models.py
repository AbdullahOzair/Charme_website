"""
Cart and Order models for Charmé e-commerce.
"""

from django.db import models, transaction
from django.conf import settings
from django.core.validators import MinValueValidator
from decimal import Decimal
import uuid


class Cart(models.Model):
    """Shopping cart for users."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='cart'
    )
    session_id = models.CharField(max_length=255, blank=True, null=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        if self.user:
            return f"Cart - {self.user.email}"
        return f"Cart - {str(self.id)[:8]}"

    @property
    def total_items(self):
        return sum(item.quantity for item in self.items.all())

    @property
    def total_price(self):
        return sum(item.subtotal for item in self.items.all())

    @property
    def is_empty(self):
        return self.items.count() == 0


class CartItem(models.Model):
    """Individual items in cart — either a regular product or a custom design."""
    cart = models.ForeignKey(Cart, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey(
        'products.Product', on_delete=models.CASCADE, null=True, blank=True
    )
    custom_design = models.ForeignKey(
        'customization.CustomDesign',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='cart_items',
    )
    snapshot = models.JSONField(default=dict, blank=True, editable=False)
    quantity = models.PositiveIntegerField(default=1, validators=[MinValueValidator(1)])
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ['cart', 'product']  # only enforced when product is not null

    def __str__(self):
        if self.custom_design:
            return f"{self.quantity}x [Custom] {self.custom_design.name}"
        return f"{self.quantity}x {self.product.name}"

    @property
    def subtotal(self):
        if self.custom_design:
            return self.custom_design.total_price * self.quantity
        return self.product.final_price * self.quantity


class Order(models.Model):
    """Customer orders."""
    
    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        PAID = 'paid', 'Paid'
        SHIPPED = 'shipped', 'Shipped'
        DELIVERED = 'delivered', 'Delivered'
        CANCELLED = 'cancelled', 'Cancelled'

    checkout_key = models.UUIDField(unique=True, null=True, editable=False)
    checkout_digest = models.CharField(max_length=64, blank=True, editable=False)
    customer_email = models.EmailField(blank=True)
    coupon = models.ForeignKey('cart.Coupon', on_delete=models.SET_NULL, null=True, blank=True)
    coupon_code = models.CharField(max_length=50, blank=True)
    discount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0'))
    reserved_until = models.DateTimeField(null=True, blank=True, db_index=True)
    released_at = models.DateTimeField(null=True, blank=True)

    order_number = models.CharField(max_length=20, unique=True, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='orders'
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING
    )
    
    # Shipping info
    shipping_name = models.CharField(max_length=100)
    shipping_address = models.TextField()
    shipping_city = models.CharField(max_length=100)
    shipping_phone = models.CharField(max_length=20)
    
    # Totals
    subtotal = models.DecimalField(max_digits=10, decimal_places=2)
    shipping_cost = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0'))
    total = models.DecimalField(max_digits=10, decimal_places=2)
    
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.order_number

    def save(self, *args, **kwargs):
        if not self.order_number:
            self.order_number = self._generate_order_number()
        enabled = (
            self.status == self.Status.SHIPPED and settings.CUSTOMER_SHIPPED_EMAIL_ENABLED
            or self.status == self.Status.DELIVERED and settings.CUSTOMER_DELIVERED_EMAIL_ENABLED
        )
        fields = kwargs.get('update_fields')
        if not enabled or self._state.adding or (fields is not None and 'status' not in fields):
            return super().save(*args, **kwargs)
        from .notifications import notify_fulfillment
        with transaction.atomic():
            previous = Order.objects.select_for_update().values_list('status', flat=True).get(pk=self.pk)
            super().save(*args, **kwargs)
            if previous != self.status:
                transaction.on_commit(lambda pk=self.pk, status=self.status: notify_fulfillment(pk, status))

    def _generate_order_number(self):
        import random
        import string
        from django.utils import timezone
        date_str = timezone.now().strftime('%Y%m%d')
        random_str = ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))
        return f"CHR-{date_str}-{random_str}"


class OrderItem(models.Model):
    """Individual items in an order."""
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey('products.Product', on_delete=models.SET_NULL, null=True)
    product_name = models.CharField(max_length=200)
    image_key = models.CharField(max_length=255, blank=True, editable=False)
    customization = models.JSONField(default=dict, blank=True, editable=False)
    inventory = models.JSONField(default=dict, blank=True, editable=False)
    product_price = models.DecimalField(max_digits=10, decimal_places=2)
    quantity = models.PositiveIntegerField(default=1)

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValueError('Order items are immutable after checkout.')
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.quantity}x {self.product_name}"

    @property
    def subtotal(self):
        if self.product_price is None:
            return Decimal('0')
        return self.product_price * self.quantity

