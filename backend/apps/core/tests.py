from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core import mail
from django.db import DatabaseError
from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APITestCase

from .models import ContactMessage, ContactRateLimit


@override_settings(
    CONTACT_EMAIL_PROVIDER='django',
    CONTACT_FROM_EMAIL='sender@example.com',
    CONTACT_TO_EMAIL='flaircharmz@gmail.com',
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    CORS_ALLOWED_ORIGINS=['https://flaircharmz.com'],
)
class ContactTests(APITestCase):
    url = '/api/v1/contact/'
    payload = {
        'full_name': 'Test Customer', 'email': 'visitor@example.com',
        'message': 'Development test inquiry only.', 'inquiry_type': 'shipping',
        'order_number': 'TEST-123', 'phone': '0311 0000000',
    }

    def submit(self, data=None, **headers):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(self.url, self.payload if data is None else data, format='json', **headers)

    def test_saved_and_notified(self):
        response = self.submit(HTTP_ORIGIN='https://flaircharmz.com', HTTP_AUTHORIZATION='Bearer expired')
        self.assertEqual(response.status_code, 201)
        inquiry = ContactMessage.objects.get()
        self.assertEqual(response.json(), {'success': True, 'reference': str(inquiry.reference)})
        self.assertEqual(inquiry.email_notification_status, 'sent')
        self.assertEqual(inquiry.status, 'new')
        self.assertEqual(inquiry.order_number, 'TEST-123')
        email, = mail.outbox
        self.assertEqual(email.reply_to, [self.payload['email']])
        self.assertEqual(email.to, ['flaircharmz@gmail.com'])
        self.assertEqual(email.from_email, 'FlairCharmz <sender@example.com>')
        self.assertIn('Shipping & Delivery', email.subject)
        self.assertIn(self.payload['message'], email.body)
        self.assertIn(str(inquiry.reference), email.body)

    def test_legacy_charm_club(self):
        response = self.submit({
            'name': 'Charm Club', 'email': 'club@example.com', 'subject': 'Charm Club newsletter request',
            'message': 'Please add this email address to the FlairCharmz newsletter.',
        })
        self.assertEqual(response.status_code, 201)
        self.assertEqual(ContactMessage.objects.get().subject, 'Charm Club newsletter request')

    def test_duplicate(self):
        first = self.submit()
        second = self.submit()
        self.assertEqual(second.status_code, 200)
        self.assertEqual(first.json(), second.json())
        self.assertEqual(ContactMessage.objects.count(), 1)
        self.assertEqual(len(mail.outbox), 1)

    def test_errors(self):
        for field in ('full_name', 'email', 'inquiry_type', 'message'):
            data = self.payload.copy()
            del data[field]
            self.assertEqual(self.submit(data).status_code, 400)
        for field, value in [
            ('email', 'invalid'), ('email', 'x@example.com\r\nBcc: other@example.com'),
            ('inquiry_type', 'invalid'), ('message', 'x' * 3001), ('message', 'short'),
            ('phone', '123'), ('order_number', 'x' * 101), ('subject', 'x' * 201),
            ('full_name', 'a\nBcc: x'), ('full_name', 'x'), ('message', 1234567890),
            ('status', 'resolved'), ('admin_notes', 'text'), ('email_notification_status', 'sent'),
        ]:
            with self.subTest(field=field, value=value[:20] if isinstance(value, str) else value):
                self.assertEqual(self.submit({**self.payload, field: value}).status_code, 400)
        self.assertEqual(self.submit([]).status_code, 400)
        for raw in ('{', ' ' * 17000):
            self.assertEqual(self.client.post(self.url, raw, content_type='application/json').status_code, 400)
        self.assertFalse(ContactMessage.objects.exists())
        self.assertFalse(mail.outbox)

    def test_rate_limit(self):
        for index in range(6):
            result = self.submit({**self.payload, 'subject': str(index)}, HTTP_X_FORWARDED_FOR=str(index))
            self.assertEqual(result.status_code, 201 if index < 5 else 429)
        self.assertIn('Retry-After', result)
        self.assertEqual(ContactMessage.objects.count(), 5)

    def test_peer_limit_applies_to_invalid_requests_and_ignores_forwarded_ips(self):
        self.assertEqual(self.submit({}).status_code, 400)
        ContactRateLimit.objects.update(count=120)
        self.assertEqual(self.submit(HTTP_X_FORWARDED_FOR='203.0.113.1').status_code, 429)
        self.assertEqual(self.submit(REMOTE_ADDR='192.0.2.1').status_code, 201)

    def test_optional_fields_and_separate_inquiries(self):
        data = {**self.payload, 'subject': 'Question'}
        self.assertEqual(self.submit(data).status_code, 201)
        del data['subject']
        self.assertEqual(self.submit(data).status_code, 201)
        self.assertEqual(self.submit({**data, 'subject': ''}).status_code, 200)
        self.assertEqual(len(mail.outbox), 2)

    def test_origin_and_private_access(self):
        self.assertEqual(self.submit(HTTP_ORIGIN='https://other.example').status_code, 403)
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.assertEqual(self.client.get(self.url + '1/').status_code, 404)

    @patch('apps.core.notifications.EmailMultiAlternatives.send', side_effect=OSError('Offline'))
    def test_delivery_failure_keeps_message(self, send):
        self.assertEqual(self.submit().status_code, 201)
        self.assertEqual(ContactMessage.objects.get().email_notification_status, 'failed')
        send.assert_called_once()

    @patch('apps.core.views.store_inquiry', side_effect=DatabaseError)
    def test_storage_failure(self, store):
        self.assertEqual(self.submit().status_code, 503)
        self.assertFalse(mail.outbox)

    @override_settings(CONTACT_EMAIL_PROVIDER='resend', RESEND_API_KEY='mock-key')
    @patch('apps.core.notifications.requests.post')
    def test_https_provider(self, post):
        post.return_value.status_code = 200
        post.return_value.json.return_value = {'id': 'test-id'}
        self.submit()
        self.assertEqual(ContactMessage.objects.get().email_notification_status, 'sent')
        payload = post.call_args.kwargs['json']
        self.assertEqual(payload['reply_to'], self.payload['email'])
        self.assertEqual(payload['to'], ['flaircharmz@gmail.com'])
        post.return_value.status_code = 403
        self.submit({**self.payload, 'subject': 'Failure'})
        self.assertEqual(ContactMessage.objects.get(subject='Failure').email_notification_status, 'failed')

    @override_settings(STATICFILES_STORAGE='django.contrib.staticfiles.storage.StaticFilesStorage')
    def test_admin_permissions(self):
        self.submit()
        inquiry = ContactMessage.objects.get()
        url = reverse('admin:core_contactmessage_change', args=[inquiry.pk])
        self.assertEqual(self.client.get(url).status_code, 302)
        user = get_user_model().objects.create(email='staff@example.com', is_staff=True)
        self.client.force_login(user)
        self.assertEqual(self.client.get(url).status_code, 403)
        user.user_permissions.add(Permission.objects.get(codename='view_contactmessage'))
        self.assertContains(self.client.get(url), self.payload['message'])
        self.assertContains(self.client.get(reverse('admin:core_contactmessage_changelist')), inquiry.email)
        self.assertEqual(self.client.post(url, {'status': 'resolved'}).status_code, 403)
        user.user_permissions.add(Permission.objects.get(codename='change_contactmessage'))
        self.assertEqual(self.client.post(url, {'status': 'resolved', 'admin_notes': 'Reviewed'}).status_code, 302)
        inquiry.refresh_from_db()
        self.assertEqual(inquiry.status, 'resolved')
        self.assertEqual(inquiry.admin_notes, 'Reviewed')
