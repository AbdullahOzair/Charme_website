"""Private owner alerts for newly confirmed orders."""
import logging

from django.conf import settings

from apps.core.notifications import send_notification
from apps.payments.models import Payment
from .models import Order

logger = logging.getLogger(__name__)


def notify_owner(order_id):
    """Check the committed payment state and keep delivery failures out of checkout."""
    try:
        order = Order.objects.select_related('payment').prefetch_related('items').get(pk=order_id)
        payment = order.payment
        if order.status == Order.Status.CANCELLED or payment.reconciliation_issue:
            return
        if payment.method == Payment.Method.COD and payment.status == Payment.Status.PENDING:
            status = 'Cash on Delivery - Payment due'
        elif payment.status == Payment.Status.SUCCEEDED:
            method = 'Raast' if payment.gateway_response.get('intent') == 'RAAST' else payment.get_method_display()
            status = f'{method} - Payment verified'
        else:
            return

        items = '\n'.join(f'{item.quantity} x {item.product_name}' for item in order.items.all())
        body = (
            f'Order #{order.order_number}\n'
            f'Payment: {status}\n'
            f'Total: {payment.currency} {order.total:.2f}\n\n'
            f'Items:\n{items}\n\n'
            'Open Django Admin for customer and delivery details.'
        )
        send_notification(
            provider=settings.ORDER_EMAIL_PROVIDER, sender=settings.ORDER_FROM_EMAIL,
            recipient=settings.ORDER_TO_EMAIL, subject=f'[FlairCharmz] New order #{order.order_number}',
            body=body, reference=f'order-{order.order_number}',
        )
        logger.info('Order %s notification accepted by provider', order_id)
    except Exception as exc:
        # Never log provider responses, credentials or customer information.
        logger.warning('Order %s notification failed (%s)', order_id, type(exc).__name__)
