"""Atomic checkout and inventory reservations. No gateway I/O belongs here."""
from collections import Counter
from datetime import timedelta
from decimal import Decimal
from functools import wraps
from time import sleep

from django.db import connection, transaction, OperationalError
from django.db.models import F
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.cart.models import Coupon
from apps.customization.models import CustomDesign
from apps.payments.models import Payment, PaymentAttempt
from apps.products.catalog import invalidate_catalog
from .models import Order, OrderItem
from .notifications import notify_owner
from .pricing import STOCK, digest, quote, validate_inventory, eligible_coupon, money

RESERVATION = timedelta(minutes=30)


class CheckoutConflict(Exception):
    def __init__(self, message, summary=None):
        self.data = {'error': message}
        if summary is not None:
            self.data['summary'] = summary


def atomic_write(fn):
    # Shared-cache SQLite can signal SQLITE_LOCKED immediately. Retry only the
    # rolled-back local transaction, never a request to the payment provider.
    @wraps(fn)
    def run(*args, **kwargs):
        for retry in range(5):
            try:
                with transaction.atomic():
                    return fn(*args, **kwargs)
            except OperationalError as exc:
                if connection.vendor != 'sqlite' or 'locked' not in str(exc).lower() or retry == 4:
                    raise
                sleep(0.01 * 2 ** retry)
    return run


def lock_customer(user):
    # SQLite has no row locks. Start with a write to avoid upgrading a read
    # transaction while another checkout is committing. PostgreSQL locks one row.
    users = type(user).objects.filter(pk=user.pk)
    if connection.vendor == 'sqlite':
        users.update(id=F('id'))
    else:
        users.select_for_update().get()


def adjust_stock(order, reserve):
    quantities = Counter()
    for line in order.items.all():
        quantities.update(line.inventory)
    if reserve:
        validate_inventory(quantities, lock=True)
    for key, count in sorted(quantities.items()):
        kind, pk = key.split(':')
        rows = STOCK[kind].objects.filter(pk=pk)
        if reserve:
            rows = rows.filter(stock__gte=count, is_active=True)
        if rows.update(stock=F('stock') + (-count if reserve else count)) != 1:
            raise ValidationError('Availability changed. Please review your order.')
    invalidate_catalog()
    if order.coupon_id:
        coupons = Coupon.objects.filter(pk=order.coupon_id)
        if not reserve:
            coupons = coupons.filter(times_used__gt=0)
        if coupons.update(times_used=F('times_used') + (1 if reserve else -1)) != 1:
            raise ValidationError('The coupon could not be reserved or released.')


def finish_reservation(order):
    """Convert a reservation to a sale, preserving the saved design."""
    design_ids = [line.customization['design_id'] for line in order.items.all() if line.customization]
    CustomDesign.objects.filter(user_id=order.user_id, pk__in=design_ids).update(
        status=CustomDesign.STATUS_ORDERED
    )
    order.reserved_until = None
    order.save(update_fields=['reserved_until', 'updated_at'])
    # Both COD and verified online payments reach this once, inside the sale transaction.
    transaction.on_commit(lambda: notify_owner(order.pk))


def release_reservation(order):
    """Call with a locked order. An already released or completed order is a no-op."""
    if not order.reserved_until or order.released_at or order.status != Order.Status.PENDING:
        return
    adjust_stock(order, reserve=False)
    order.released_at = timezone.now()
    order.reserved_until = None
    order.save(update_fields=['released_at', 'reserved_until', 'updated_at'])


def restore_reservation(order):
    if not order.released_at:
        return
    if order.coupon_code:
        coupon = eligible_coupon(order.coupon_code, order.user_id, order.subtotal, lock=True)
        if (coupon.pk != order.coupon_id or money(min(order.subtotal, coupon.calculate_discount(order.subtotal))) != order.discount):
            raise ValidationError('The original coupon is no longer available.')
    adjust_stock(order, reserve=True)
    order.released_at = None
    order.reserved_until = timezone.now() + RESERVATION
    order.save(update_fields=['released_at', 'reserved_until', 'updated_at'])


@atomic_write
def place_order(request, data, get_cart):
    user = request.user
    lock_customer(user)
    key = data['checkout_key']
    fingerprint = digest(data)
    existing = Order.objects.filter(checkout_key=key).select_related('payment').first()
    if existing:
        if existing.user_id != user.pk or existing.checkout_digest != fingerprint:
            raise CheckoutConflict('This checkout has already been submitted. Check your orders.')
        return existing, False

    raast = data['payment_method'] == 'raast'
    method = Payment.Method.SAFEPAY if raast else data['payment_method']
    if method == Payment.Method.SAFEPAY:
        from apps.payments.safepay import configured
        if raast:
            from django.conf import settings
            if not settings.SAFEPAY_RAAST_ENABLED:
                raise ValidationError('Raast is unavailable. Please select another payment method.')
        if not configured():
            raise ValidationError('Online payment is unavailable. Please choose Cash on Delivery.')
    cart = get_cart(request)
    lines, coupon, summary = quote(cart, data['coupon_code'], lock=True)
    if not lines:
        raise CheckoutConflict('Your cart is empty. Check your orders before placing another order.')
    total = Decimal(summary['total'])
    if data['quote_id'] != summary['quote_id'] or data['expected_total'] != total:
        raise CheckoutConflict('Your cart or price changed. Review the new total and confirm again.', summary)
    if method == Payment.Method.SAFEPAY and not total:
        raise ValidationError('For a zero total, choose Cash on Delivery.')

    order = Order.objects.create(
        user=user, checkout_key=key, checkout_digest=fingerprint,
        shipping_name=data['shipping_name'], shipping_address=data['shipping_address'],
        shipping_phone=data['shipping_phone'], shipping_city=data['shipping_city'],
        customer_email=data['customer_email'], notes=data['notes'],
        coupon=coupon, coupon_code=coupon.code if coupon else '',
        subtotal=Decimal(summary['subtotal']), shipping_cost=Decimal(summary['shipping_cost']),
        discount=Decimal(summary['discount']), total=total,
        reserved_until=timezone.now() + RESERVATION if method == Payment.Method.SAFEPAY else None,
    )
    OrderItem.objects.bulk_create([
        OrderItem(order=order, product=line.item.product,
                  product_name=line.item.product.name if line.item.product_id else line.customization['name'],
                  image_key=line.customization.get('preview', '') or line.item.snapshot.get('image', ''),
                  product_price=line.unit_price, quantity=line.item.quantity,
                  customization=line.customization, inventory=line.inventory)
        for line in lines
    ])
    payment = Payment.objects.create(order=order, method=method, amount=total,
                                     gateway_response={'intent': 'RAAST'} if raast else {},
                                     customer_phone=order.shipping_phone, notes=order.notes)
    if method == Payment.Method.SAFEPAY:
        PaymentAttempt.objects.create(payment=payment)
    adjust_stock(order, reserve=True)
    if method == Payment.Method.COD:
        finish_reservation(order)
    cart.items.filter(pk__in=[line.item.pk for line in lines]).delete()
    return order, True
