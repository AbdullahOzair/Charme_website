import base64
from io import BytesIO
from tempfile import TemporaryDirectory
from unittest.mock import patch

import requests
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.orders.media import store
from apps.orders.models import Order, OrderItem
from apps.orders.notifications import notify_owner, render_order
from apps.payments.models import Payment
from .models import ContactMessage, EmailNotification
from .notifications import notify_inquiry


@override_settings(
    ORDER_EMAIL_PROVIDER='resend', CONTACT_EMAIL_PROVIDER='resend',
    ORDER_FROM_EMAIL='notifications@mail.flaircharmz.com', CONTACT_FROM_EMAIL='notifications@mail.flaircharmz.com',
    ORDER_TO_EMAIL='flaircharmz@gmail.com', CONTACT_TO_EMAIL='flaircharmz@gmail.com',
    FRONTEND_URL='http://localhost:3000', BACKEND_URL='http://localhost:8000', RESEND_API_KEY='mock-key',
    CUSTOMER_ORDER_EMAIL_ENABLED=False, CUSTOMER_PAYMENT_EMAIL_ENABLED=False,
    CUSTOMER_CONTACT_EMAIL_ENABLED=False, CUSTOMER_SHIPPED_EMAIL_ENABLED=False,
    CUSTOMER_DELIVERED_EMAIL_ENABLED=False, CLOUDINARY_CLOUD_NAME=None,
)
class BrandedEmailTests(TestCase):
    def setUp(self):
        mock = patch('apps.core.notifications.requests.post')
        self.post = mock.start()
        self.addCleanup(mock.stop)
        self.post.return_value.status_code = 200
        self.post.return_value.json.return_value = {'id': 'provider-id'}
        self.order = Order.objects.create(
            user=User.objects.create_user('buyer@example.test'), customer_email='buyer@example.test',
            shipping_name='Amina & <Buyer>', shipping_address='Example Road', shipping_city='Lahore',
            shipping_phone='03000000000', subtotal=1200, shipping_cost=200, discount=100, total=1300,
        )
        self.payment = Payment.objects.create(order=self.order, method='cod', amount=1300)
        self.item = OrderItem.objects.create(
            order=self.order, product_name='Pearl <Bracelet>', product_price=600, quantity=2,
        )

    def submit_inquiry(self, **fields):
        data = dict(full_name='Amina <b>Buyer</b>', email='visitor@example.test', inquiry_type='custom',
                    subject='A little gift', message='A <script>alert(1)</script> & a butterfly.')
        with self.captureOnCommitCallbacks(execute=True):
            return APIClient().post('/api/v1/contact/', {**data, **fields}, format='json')

    def test_owner_order_payload_and_durable_deduplication(self):
        notify_owner(self.order.pk)
        notify_owner(self.order.pk)
        self.post.assert_called_once()
        payload = self.post.call_args.kwargs['json']
        self.assertEqual(payload['from'], 'FlairCharmz <notifications@mail.flaircharmz.com>')
        self.assertEqual(payload['to'], ['flaircharmz@gmail.com'])
        self.assertIn('Payment due', payload['html'])
        self.assertNotIn('Amount paid', payload['html'])
        self.assertIn('Amina &amp; &lt;Buyer&gt;', payload['html'])
        self.assertIn('Pearl &lt;Bracelet&gt;', payload['html'])
        self.assertIn('Rs. 1,300.00', payload['text'])
        self.assertIn('https://charme-website.onrender.com' + reverse('admin:orders_order_change',
                      args=[self.order.pk]), payload['html'])
        self.assertNotIn('localhost', payload['html'])
        self.assertNotIn('mock-key', payload['html'])
        self.assertNotIn('attachments', payload)
        entry = EmailNotification.objects.get()
        self.assertEqual(entry.status, 'accepted')
        self.assertEqual(entry.provider_id, 'provider-id')
        self.assertEqual(entry.event_key, self.post.call_args.kwargs['headers']['Idempotency-Key'])

    def test_inquiry_escapes_content_and_keeps_plain_text(self):
        message = '<script>alert(1)</script>\n' + 'a' * 2900
        response = self.submit_inquiry(message=message, full_name='A' * 120)
        self.assertEqual(response.status_code, 201)
        inquiry = ContactMessage.objects.get()
        notify_inquiry(inquiry)
        self.post.assert_called_once()
        payload = self.post.call_args.kwargs['json']
        self.assertEqual(payload['reply_to'], inquiry.email)
        self.assertIn('&lt;script&gt;alert(1)&lt;/script&gt;', payload['html'])
        self.assertNotIn('<script>', payload['html'])
        self.assertIn(message, payload['text'])
        self.assertIn(reverse('admin:core_contactmessage_change', args=[inquiry.pk]), payload['html'])
        self.assertIn('mailto:visitor@example.test', payload['html'])
        self.assertEqual(inquiry.email_notification_status, 'sent')
        self.assertEqual(EmailNotification.objects.get().provider_id, 'provider-id')

    def test_private_images_and_fallbacks(self):
        with TemporaryDirectory() as root, override_settings(ORDER_MEDIA_ROOT=root):
            source = BytesIO()
            Image.new('RGB', (400, 300), 'pink').save(source, 'PNG')
            key = store(source.getvalue(), 'png')
            OrderItem.objects.filter(pk=self.item.pk).update(image_key=key)
            OrderItem.objects.create(
                order=self.order, product_name='Custom bracelet', product_price=10, image_key=key,
                customization={'design_id': 24, 'config': {'braceletLength': 17.5, 'selectedBeads': [1, 2]},
                               'components': [{'name': 'Heart charm', 'kind': 'charm'}]},
            )
            OrderItem.objects.create(order=self.order, product_name='Missing image', product_price=10,
                                     image_key='order-media/' + '1' * 64 + '.png')
            email = render_order(self.order, 'customer_order_confirmation')
            self.assertEqual(len(email.attachments), 2)
            self.assertNotIn('order-media/', email.html)
            self.assertNotIn('data:image', email.html)
            for attachment in email.attachments:
                self.assertIn('cid:' + attachment['content_id'], email.html)
                with Image.open(BytesIO(base64.b64decode(attachment['content']))) as image:
                    self.assertEqual(image.size, (180, 180))
            self.assertIn('Missing image', email.html)
            self.assertIn('Design #24', email.html)
            self.assertIn('Heart charm', email.html)
            self.assertIn('Imagined by you.', email.html)
            self.assertIn('https://flaircharmz.com/orders/' + self.order.order_number, email.html)

    def test_retry_uses_same_payload_and_key(self):
        self.post.side_effect = [requests.Timeout(), self.post.return_value]
        notify_owner(self.order.pk)
        self.assertEqual(self.post.call_count, 2)
        self.assertEqual(self.post.call_args_list[0], self.post.call_args_list[1])
        entry = EmailNotification.objects.get()
        self.assertEqual((entry.attempts, entry.status), (2, 'accepted'))

    def test_quota_failure_does_not_retry_or_lose_inquiry(self):
        self.post.return_value.status_code = 429
        self.assertEqual(self.submit_inquiry().status_code, 201)
        self.post.assert_called_once()
        self.assertEqual(ContactMessage.objects.get().email_notification_status, 'failed')
        entry = EmailNotification.objects.get()
        self.assertEqual((entry.status, entry.error_code), ('failed', 'http_429'))

    @override_settings(CUSTOMER_ORDER_EMAIL_ENABLED=True, CUSTOMER_PAYMENT_EMAIL_ENABLED=True)
    def test_customer_order_suppresses_redundant_payment(self):
        self.payment.status = 'succeeded'
        self.payment.completed_at = timezone.now()
        self.payment.save()
        notify_owner(self.order.pk)
        self.assertEqual(self.post.call_count, 2)
        payload = self.post.call_args.kwargs['json']
        self.assertEqual(payload['to'], ['buyer@example.test'])
        self.assertEqual(payload['reply_to'], 'flaircharmz@gmail.com')
        self.assertIn('Payment verified', payload['html'])
        self.assertNotIn('View Order in Admin', payload['html'])
        self.assertNotIn('payment_confirmation', EmailNotification.objects.values_list('kind', flat=True))

    @override_settings(CUSTOMER_PAYMENT_EMAIL_ENABLED=True)
    def test_payment_email_only_when_paid(self):
        notify_owner(self.order.pk)
        self.post.assert_called_once()
        self.payment.status = 'succeeded'
        self.payment.completed_at = timezone.now()
        self.payment.save()
        notify_owner(self.order.pk)
        self.assertEqual(self.post.call_count, 2)
        self.assertIn('Your payment is confirmed', self.post.call_args.kwargs['json']['html'])
        self.assertIn('Crafted with Love, Styled with Flair.', self.post.call_args.kwargs['json']['text'])

    @override_settings(CUSTOMER_SHIPPED_EMAIL_ENABLED=True, CUSTOMER_DELIVERED_EMAIL_ENABLED=True)
    def test_status_changes_only(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.order.status = 'shipped'
            self.order.save()
        with self.captureOnCommitCallbacks(execute=True):
            self.order.save()
            self.order.status = 'delivered'
            self.order.save(update_fields=['status'])
        self.assertEqual(self.post.call_count, 2)
        self.assertIn('on its way', self.post.call_args_list[0].kwargs['json']['subject'])
        self.assertIn('arrived', self.post.call_args_list[1].kwargs['json']['subject'])
        for call in self.post.call_args_list:
            self.assertIn('https://wa.me/923111170093', call.kwargs['json']['html'])
            self.assertNotIn('Internal business notification', call.kwargs['json']['html'])

    @override_settings(CUSTOMER_CONTACT_EMAIL_ENABLED=True)
    def test_acknowledgment_is_throttled_and_excludes_original_message(self):
        self.submit_inquiry()
        self.submit_inquiry(message='A second, different question.')
        self.assertEqual(self.post.call_count, 3)
        acknowledgment = self.post.call_args_list[1].kwargs['json']
        self.assertEqual(acknowledgment['to'], ['visitor@example.test'])
        self.assertNotIn('alert(1)', acknowledgment['html'])
        self.assertNotIn('alert(1)', acknowledgment['text'])

    @override_settings(CUSTOMER_ORDER_EMAIL_ENABLED=True, CUSTOMER_SHIPPED_EMAIL_ENABLED=True)
    def test_quota_reserves_capacity_for_both_order_emails(self):
        EmailNotification.objects.bulk_create([
            EmailNotification(event_key=f'prior-{i}', kind='owner_new_order', status='accepted')
            for i in range(79)
        ])
        notify_owner(self.order.pk)
        self.assertEqual(self.post.call_count, 2)
        self.assertEqual(self.post.call_args_list[0].kwargs['json']['to'], ['flaircharmz@gmail.com'])
        self.assertEqual(self.post.call_args_list[1].kwargs['json']['to'], [self.order.customer_email])
        with self.captureOnCommitCallbacks(execute=True):
            self.order.status = 'shipped'
            self.order.save(update_fields=['status'])
        self.assertEqual(self.post.call_count, 2)
        self.assertEqual(EmailNotification.objects.get(kind='order_shipped').error_code, 'quota_reserved')

    def test_explicit_test_sends_one_fictional_email_to_owner(self):
        call_command('preview_emails', send_test=True)
        self.post.assert_called_once()
        payload = self.post.call_args.kwargs['json']
        self.assertEqual(payload['to'], ['flaircharmz@gmail.com'])
        self.assertTrue(payload['subject'].startswith('[TEST]'))
        self.assertIn('PREVIEW-001', payload['text'])
        self.assertEqual(EmailNotification.objects.get().kind, 'owner_test')

    def test_preview_command_never_sends(self):
        with TemporaryDirectory() as output:
            call_command('preview_emails', output=output)
            self.post.assert_not_called()
            self.assertFalse(EmailNotification.objects.exists())
