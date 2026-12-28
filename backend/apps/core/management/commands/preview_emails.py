"""Render only fictional data. Sending one owner test requires an explicit flag."""
import base64
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.accounts.models import User
from apps.core.models import ContactMessage
from apps.core.notifications import render_inquiry, send_notification
from apps.orders.models import Order, OrderItem
from apps.orders.notifications import make_thumbnail, render_order
from apps.payments.models import Payment


def sample_order(style, paid=False, status=None):
    now = timezone.now()
    order = Order(
        pk=999999999, order_number='PREVIEW-001', user=User(email='buyer@example.test'),
        customer_email='buyer@example.test', shipping_name='Amina Khan', shipping_phone='+92 300 0000000',
        shipping_address='Sample House, Example Road', shipping_city='Rawalpindi',
        created_at=now, status=status or ('paid' if paid else 'pending'),
    )
    items = []
    if style in ('standard', 'mixed'):
        items.append(OrderItem(pk=1, order=order, product_name='Pearl Ribbon Bracelet',
                               quantity=1, product_price=Decimal('850.00'), image_key='image2.jpg'))
    if style in ('custom', 'mixed'):
        items.append(OrderItem(
            pk=2, order=order, product_name='Blush Butterfly', quantity=2,
            product_price=Decimal('720.00'), image_key='image1.jpg',
            customization={'design_id': 42, 'config': {'braceletLength': 17.5, 'selectedBeads': [1] * 20,
                           'selectedCharms': [{'variantColor': 'Rose gold'}]},
                           'components': [{'kind': 'charm', 'name': 'Butterfly'}]},
        ))
    order._prefetched_objects_cache = {'items': items}
    order.subtotal = sum(item.subtotal for item in items)
    order.shipping_cost = Decimal('200')
    order.discount = Decimal('100')
    order.total = order.subtotal + order.shipping_cost - order.discount
    Payment(order=order, method='safepay' if paid else 'cod', status='succeeded' if paid else 'pending',
            amount=order.total, completed_at=now if paid else None)
    return order


def sample_image(item):
    return make_thumbnail(settings.BASE_DIR.parent / 'frontend' / 'public' / item.image_key)


def previews():
    for style in ('standard', 'custom', 'mixed'):
        order = sample_order(style)
        for kind in ('owner_new_order', 'customer_order_confirmation'):
            yield f'{kind}_{style}_cod', render_order(order, kind, image_loader=sample_image)
    paid = sample_order('mixed', paid=True)
    for kind in ('owner_new_order', 'customer_order_confirmation', 'payment_confirmation'):
        yield f'{kind}_paid', render_order(paid, kind, image_loader=sample_image)
    for status in ('shipped', 'delivered'):
        order = sample_order('standard', paid=True, status=status)
        yield f'order_{status}', render_order(order, f'order_{status}')
    inquiry = ContactMessage(
        name='Amina Khan', email='buyer@example.test', phone='03000000000',
        reference=uuid4(), subject='A gift for my sister', inquiry_type='custom',
        message='Could you include a butterfly charm?\nI would love a soft pink and pearl design.',
        created_at=timezone.now(),
    )
    yield 'owner_contact_inquiry', render_inquiry(inquiry)
    yield 'customer_contact_acknowledgment', render_inquiry(inquiry, customer=True)


class Command(BaseCommand):
    help = 'Save fictional HTML and text previews, or explicitly send one owner-only Resend test.'

    def add_arguments(self, parser):
        parser.add_argument('--output', type=Path, default=settings.BASE_DIR.parent / 'email-previews')
        parser.add_argument('--send-test', action='store_true', help='Send one fictional test to the owner.')

    def handle(self, **options):
        if options['send_test']:
            if settings.ORDER_EMAIL_PROVIDER != 'resend' or settings.ORDER_TO_EMAIL != 'flaircharmz@gmail.com':
                raise CommandError('This test requires Resend and the FlairCharmz owner address.')

            def test_message():
                message = render_order(sample_order('standard'), 'owner_new_order', image_loader=sample_image)
                message.subject = '[TEST] ' + message.subject
                return message

            accepted = send_notification(
                provider='resend', sender=settings.ORDER_FROM_EMAIL, recipient=settings.ORDER_TO_EMAIL,
                kind='owner_test', reference=f'owner-test/{uuid4()}', render=test_message,
            )
            if not accepted:
                raise CommandError('Test failed. Check Email Notifications in Django Admin.')
            self.stdout.write('Resend accepted one owner test. Check the inbox separately.')
            return

        output = Path(options['output'])
        output.mkdir(parents=True, exist_ok=True)
        links = []
        for name, message in previews():
            html = message.html
            # Email clients resolve CIDs. Local browsers need adjacent image files instead.
            for attachment in message.attachments:
                filename = attachment['filename']
                (output / filename).write_bytes(base64.b64decode(attachment['content']))
                html = html.replace('cid:' + attachment['content_id'], filename)
            (output / f'{name}.html').write_text(html, encoding='utf-8')
            (output / f'{name}.txt').write_text(message.text, encoding='utf-8')
            links.append(f'<li><a href="{name}.html">{name.replace("_", " ")}</a> | <a href="{name}.txt">Text</a></li>')
        (output / 'index.html').write_text(
            '<!doctype html><html lang="en"><meta charset="utf-8"><title>FlairCharmz email previews</title>'
            '<body style="background:#FCF6F0;color:#43232E;font:16px/1.8 Arial;padding:24px;">'
            '<h1 style="font-family:Georgia">FlairCharmz email previews</h1>'
            '<p>Fictional sample data. Links use the production routes.</p><ul>' + ''.join(links) + '</ul></body></html>',
            encoding='utf-8',
        )
        self.stdout.write(f'Wrote {len(links)} preview pairs to {output.resolve()}')
