"""Order confirmations and optional customer updates from immutable purchased items."""
import base64
import logging
from contextlib import closing
from io import BytesIO
from urllib.parse import quote

from django.conf import settings
from django.template.defaultfilters import date
from django.utils import timezone
from PIL import Image, ImageOps

from apps.core.email_templates import admin_url, public_origin, render_email
from apps.core.notifications import send_notification
from apps.payments.models import Payment
from .legacy import historical_parts
from .media import media_response
from .models import Order

logger = logging.getLogger(__name__)


def _thumbnail(item):
    # Private media stays private. Only a small, metadata-free copy travels with the email.
    with closing(media_response(item.image_key)) as response:
        source = BytesIO(b''.join(response.streaming_content))
    return make_thumbnail(source)


def make_thumbnail(source):
    with Image.open(source) as image:
        if max(image.size) > 4096:
            raise ValueError('Image too large')
        image = ImageOps.exif_transpose(image)
        image.thumbnail((180, 180), Image.Resampling.LANCZOS)
        canvas = Image.new('RGB', (180, 180), '#FCF6F0')
        canvas.paste(image, ((180 - image.width) // 2, (180 - image.height) // 2),
                     image.getchannel('A') if 'A' in image.getbands() else None)
        output = BytesIO()
        canvas.save(output, 'JPEG', quality=85)
        return output.getvalue()


def _items(order, include_images, image_loader):
    items, attachments = [], []
    for item in order.items.all():
        data = item.customization or {}
        config = data.get('config') or {}
        details = []
        if data:
            if data.get('design_id'):
                details.append(f"Design #{data['design_id']}")
            if config.get('braceletLength'):
                details.append(f"{config['braceletLength']} cm")
            beads = config.get('selectedBeads')
            if isinstance(beads, list):
                details.append(f'{len(beads)} beads')
            for part in historical_parts(item):
                if part.get('name') and part.get('kind') in ('charm', 'chain', 'selectedColor', 'selectedMaterial'):
                    details.append(part['name'])
            for charm in config.get('selectedCharms', []):
                if isinstance(charm, dict) and charm.get('variantColor'):
                    details.append(charm['variantColor'])
        cid = ''
        if include_images and item.image_key and len(attachments) < 12:
            try:
                image = image_loader(item)
                cid = f'treasure-{item.pk}'
                attachments.append({
                    'content_id': cid, 'filename': cid + '.jpg',
                    'content': base64.b64encode(image).decode('ascii'),
                })
            except Exception as exc:
                logger.info('Order image unavailable (%s)', type(exc).__name__)
        items.append({'item': item, 'details': ' \u00b7 '.join(details), 'cid': cid})
    return items, attachments


def render_order(order, kind, *, include_images=True, image_loader=_thumbnail):
    payment = order.payment
    method = 'Raast' if payment.gateway_response.get('intent') == 'RAAST' else payment.get_method_display()
    paid = payment.status == Payment.Status.SUCCEEDED
    if kind == 'payment_confirmation' and not paid:
        raise ValueError('No verified payment')
    site = public_origin(settings.FRONTEND_URL, 'https://flaircharmz.com')
    context = {
        'order': order, 'payment': payment, 'method': method, 'paid': paid,
        'payment_status': 'Payment verified' if paid else 'Payment due',
        'status': 'Order placed' if order.status == Order.Status.PENDING else order.get_status_display(),
        'submitted': date(timezone.localtime(order.created_at), 'j F Y, g:i A T'),
        'cta_url': site + '/orders/' + quote(order.order_number, safe=''),
        'cta_label': 'Follow Your Order Journey',
    }
    attachments = []
    if kind in ('owner_new_order', 'customer_order_confirmation'):
        items, attachments = _items(order, include_images, image_loader)
        context.update(items=items, custom=any(row['item'].customization for row in items))
    if kind == 'owner_new_order':
        context.update(
            subject=f'New FlairCharmz Order #{order.order_number} \u2014 Rs. {order.total:,.2f}',
            preheader='A new customer order has been received.',
            heading="You've got a new order!", intro='Another little treasure has found its person.',
            cta_url=admin_url(order), cta_label='View Order in Admin',
        )
    elif kind == 'customer_order_confirmation':
        context.update(
            subject=f'Your FlairCharmz order is confirmed! #{order.order_number}',
            preheader='Your little treasure is one step closer to you.',
            heading='Order placed with love!',
            intro='Your little treasure is one step closer to you. Thank you for making FlairCharmz a part of your story.',
        )
    elif kind == 'payment_confirmation':
        context.update(
            subject=f'Payment received \u2014 FlairCharmz Order #{order.order_number}',
            heading='Your payment is confirmed.', intro='One more little step towards something beautiful.',
            preheader='Your payment has been verified.', cta_label='View Order Details',
            payment_date=date(timezone.localtime(payment.completed_at), 'j F Y, g:i A T') if payment.completed_at else '',
        )
    elif kind == 'order_shipped':
        context.update(
            subject='Your FlairCharmz treasure is on its way!', heading='A little treasure is coming your way.',
            intro='Your order has shipped. Follow its journey in your FlairCharmz account.',
            preheader='Your order has shipped.',
        )
    elif kind == 'order_delivered':
        context.update(
            subject='Your little treasure has arrived!', heading='Made with love. Delivered to you.',
            intro='Thank you for choosing FlairCharmz. We hope your little treasure feels like you.',
            preheader='Your order has been marked delivered.',
        )
    else:
        raise ValueError('Unknown order notification')
    return render_email(kind, context, attachments)


def _customer_email(order, kind, key):
    recipient = order.customer_email
    if not recipient and kind != 'customer_order_confirmation':
        recipient = order.user.email
    send_notification(
        provider=settings.ORDER_EMAIL_PROVIDER, sender=settings.ORDER_FROM_EMAIL,
        recipient=recipient, reply_to=settings.ORDER_TO_EMAIL,
        kind=kind, reference=key, render=lambda: render_order(
            order, kind, include_images=settings.ORDER_EMAIL_PROVIDER == 'resend',
        ),
    )


def notify_owner(order_id):
    """Called once after COD checkout or verified Safepay settlement, never on a browser redirect."""
    try:
        order = Order.objects.select_related('payment', 'user').prefetch_related('items').get(pk=order_id)
        payment = order.payment
        if order.status == Order.Status.CANCELLED or payment.reconciliation_issue:
            return
        paid = payment.status == Payment.Status.SUCCEEDED
        if not paid and not (payment.method == Payment.Method.COD and payment.status == Payment.Status.PENDING):
            return
    except Exception as exc:
        logger.warning('Order notification unavailable (%s)', type(exc).__name__)
        return

    # Each message has its own durable claim. A failure in one must not skip the other.
    try:
        send_notification(
            provider=settings.ORDER_EMAIL_PROVIDER, sender=settings.ORDER_FROM_EMAIL,
            recipient=settings.ORDER_TO_EMAIL, kind='owner_new_order', reference=f'order-{order.order_number}',
            render=lambda: render_order(order, 'owner_new_order', include_images=settings.ORDER_EMAIL_PROVIDER == 'resend'),
        )
    except Exception as exc:
        logger.warning('Owner order notification unavailable (%s)', type(exc).__name__)

    try:
        if settings.CUSTOMER_ORDER_EMAIL_ENABLED:
            _customer_email(order, 'customer_order_confirmation', f'customer-order/{order.pk}')
        elif paid and settings.CUSTOMER_PAYMENT_EMAIL_ENABLED:
            _customer_email(order, 'payment_confirmation', f'payment-confirmation/{payment.pk}')
    except Exception as exc:
        logger.warning('Customer order notification unavailable (%s)', type(exc).__name__)


def notify_fulfillment(order_id, status):
    try:
        order = Order.objects.select_related('payment', 'user').get(pk=order_id)
        if order.status != status or order.payment.reconciliation_issue:
            return
        if order.payment.status != Payment.Status.SUCCEEDED and not (
                order.payment.method == Payment.Method.COD and order.payment.status == Payment.Status.PENDING):
            return
        _customer_email(order, f'order_{status}', f'order-{status}/{order.pk}')
    except Exception as exc:
        logger.warning('Fulfillment notification unavailable (%s)', type(exc).__name__)
