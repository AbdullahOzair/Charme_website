"""Payments 2.0 tests. All HTTP calls to Safepay are mocked."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
import hashlib
import hmac
import json
from threading import Barrier
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import requests
from django.core import mail
from django.core.management import call_command
from django.db import close_old_connections, connections
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accessories.models import Bead, Chain, Charm, CharmVariant
from apps.cart.models import Coupon
from apps.core.models import EmailNotification
from apps.customization.models import CustomDesign
from apps.orders.models import Cart, CartItem, Order
from apps.products.models import Product
from . import safepay, settlement, raast
from .models import Payment, PaymentAttempt, PaymentEvent

ROOT = '/api/v1/'
WEBHOOK = ROOT + 'payments/safepay/webhook/'
TEST_CONFIG = dict(
    ORDER_EMAIL_PROVIDER='smtp', ORDER_FROM_EMAIL='sender@example.test', ORDER_TO_EMAIL='owner@example.test',
    CUSTOMER_ORDER_EMAIL_ENABLED=False, CUSTOMER_PAYMENT_EMAIL_ENABLED=False,
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    SAFEPAY_ENVIRONMENT='sandbox', SAFEPAY_API_KEY='sec_sample',
    SAFEPAY_SECRET_KEY='test-only', SAFEPAY_WEBHOOK_SECRET='test-webhook',
    SAFEPAY_BASE_URL='https://sandbox.api.getsafepay.com', SAFEPAY_CURRENCY='PKR',
    FRONTEND_URL='https://shop.example.test', BACKEND_URL='https://api.example.test',
)

RESEND_CONFIG = dict(
    ORDER_EMAIL_PROVIDER='resend', ORDER_FROM_EMAIL='notifications@mail.flaircharmz.com',
    ORDER_TO_EMAIL='flaircharmz@gmail.com', RESEND_API_KEY='test-only',
    CUSTOMER_ORDER_EMAIL_ENABLED=True, CUSTOMER_PAYMENT_EMAIL_ENABLED=True,
)


def assert_order_emails(test, post, order, payment_status):
    test.assertEqual(post.call_count, 2)
    owner, customer = post.call_args_list
    for call in (owner, customer):
        test.assertEqual(call.args[0], 'https://api.resend.com/emails')
        payload = call.kwargs['json']
        test.assertEqual(payload['from'], 'FlairCharmz <notifications@mail.flaircharmz.com>')
        test.assertIn(order.order_number, payload['subject'])
        test.assertIn(payment_status, payload['html'])
        test.assertIn(payment_status, payload['text'])
    test.assertEqual(owner.kwargs['json']['to'], ['flaircharmz@gmail.com'])
    test.assertEqual(customer.kwargs['json']['to'], [order.customer_email])
    test.assertEqual(customer.kwargs['json']['reply_to'], 'flaircharmz@gmail.com')
    test.assertIn('https://shop.example.test/orders/' + order.order_number, customer.kwargs['json']['html'])
    test.assertIn('View Order in Admin', owner.kwargs['json']['html'])
    test.assertNotIn('View Order in Admin', customer.kwargs['json']['html'])
    keys = [call.kwargs['headers']['Idempotency-Key'] for call in (owner, customer)]
    test.assertEqual(keys, ['order-' + order.order_number, f'customer-order/{order.pk}'])
    test.assertEqual(EmailNotification.objects.count(), 2)
    for key, provider_id in zip(keys, ['owner-id', 'customer-id']):
        notification = EmailNotification.objects.get(event_key=key)
        test.assertEqual((notification.status, notification.provider_id), ('accepted', provider_id))


def checkout_data(summary, method='cod'):
    return dict(
        shipping_name='Example Buyer', customer_email='buyer@example.test', shipping_phone='03000000000',
        shipping_address='Test Street 1', shipping_city='Lahore', payment_method=method,
        expected_total=summary['total'], quote_id=summary['quote_id'], checkout_key=str(uuid4()),
        coupon_code=summary['coupon']['code'] if summary['coupon'] else '',
    )


def product():
    return Product.objects.create(name='Bracelet', price=Decimal('420.25'), stock=5, description='Sample')


@override_settings(**TEST_CONFIG)
class CheckoutTests(TestCase):
    def setUp(self):
        self.addCleanup(raast.cache.clear)
        raast.cache.set(raast.capability_key(), {'CYBERSOURCE': True, 'RAAST': False})
        self.user = User.objects.create_user('buyer@example.test')
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.product = product()
        self.cart = Cart.objects.create(user=self.user)
        self.item = CartItem.objects.create(cart=self.cart, product=self.product)
        now = timezone.now()
        self.coupon = Coupon.objects.create(
            code='SHIP', discount_value=0, discount_type='free_shipping',
            valid_from=now - timedelta(days=1), valid_until=now + timedelta(days=1),
            usage_limit=1, minimum_order_amount=400,
        )

    def post(self, path, data):
        return self.client.post(ROOT + path + '/', data, format='json')

    def summary(self, coupon=''):
        return self.client.get(ROOT + 'cart/summary/', {'coupon': coupon}).data['data']

    def checkout(self, method='safepay', coupon=''):
        response = self.post('orders', checkout_data(self.summary(coupon), method))
        self.assertEqual(response.status_code, 201, response.data)
        self.order = Order.objects.get(pk=response.data['id'])
        self.payment = self.order.payment
        self.path = 'payments/safepay/' + self.order.order_number
        return response

    def test_owner_receives_one_cod_alert_after_commit(self):
        data = checkout_data(self.summary())
        with self.captureOnCommitCallbacks(execute=True):
            first = self.post('orders', data)
            self.assertEqual(first.status_code, 201)
            self.assertEqual(self.post('orders', data).status_code, 200)
            self.assertFalse(mail.outbox)
        email, = mail.outbox
        self.assertEqual(email.to, ['owner@example.test'])
        self.assertEqual(email.from_email, 'FlairCharmz <sender@example.test>')
        self.assertIn(first.data['order_number'], email.subject)
        self.assertIn('Payment due', email.body)
        self.assertIn('PKR 620.25', email.body)
        self.assertIn('1 x Bracelet', email.body)
        self.assertIn(data['shipping_address'], email.body)
        self.assertIn(data['shipping_address'], email.alternatives[0][0])

    @override_settings(**RESEND_CONFIG)
    @patch('apps.core.notifications.requests.post')
    def test_cod_sends_owner_and_checkout_customer_once(self, post):
        post.return_value.status_code = 200
        post.return_value.json.side_effect = [{'id': 'owner-id'}, {'id': 'customer-id'}]
        data = checkout_data(self.summary())
        data['customer_email'] = 'checkout@example.test'
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.post('orders', data).status_code, 201)
            self.assertEqual(self.post('orders', data).status_code, 200)
            post.assert_not_called()
        order = Order.objects.get()
        self.assertNotEqual(order.user.email, order.customer_email)
        assert_order_emails(self, post, order, 'Payment due')

    @override_settings(**RESEND_CONFIG)
    @patch('apps.core.notifications.requests.post')
    def test_either_resend_failure_leaves_checkout_and_other_email_intact(self, post):
        for failed in ('owner_new_order', 'customer_order_confirmation'):
            with self.subTest(failed=failed):
                post.reset_mock()
                post.return_value.status_code = 200
                post.return_value.json.return_value = {'id': 'accepted-id'}
                failed_response = requests.Response()
                failed_response.status_code = 403
                sent = post.return_value
                post.side_effect = [failed_response, sent] if failed == 'owner_new_order' else [sent, failed_response]
                if self.cart.is_empty:
                    CartItem.objects.create(cart=self.cart, product=self.product)
                with self.captureOnCommitCallbacks(execute=True):
                    result = self.post('orders', checkout_data(self.summary()))
                self.assertEqual(result.status_code, 201)
                self.assertEqual(post.call_count, 2)
                self.assertFalse(self.cart.items.exists())
                self.assertTrue(Order.objects.filter(pk=result.data['id']).exists())
                keys = [call.kwargs['headers']['Idempotency-Key'] for call in post.call_args_list]
                records = EmailNotification.objects.filter(event_key__in=keys)
                self.assertEqual(records.get(kind=failed).status, 'failed')
                self.assertEqual(records.exclude(kind=failed).get().provider_id, 'accepted-id')

    @override_settings(
        EMAIL_BACKEND='django.core.mail.backends.smtp.EmailBackend', EMAIL_HOST='smtp.gmail.com',
        EMAIL_PORT=587, EMAIL_USE_TLS=True, EMAIL_USE_SSL=False,
        EMAIL_HOST_USER='sender@example.test', EMAIL_HOST_PASSWORD='test-only',
    )
    @patch('django.core.mail.backends.smtp.smtplib.SMTP')
    def test_smtp_order_delivery_uses_tls_and_configured_recipient(self, smtp):
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.post('orders', checkout_data(self.summary())).status_code, 201)
        smtp.assert_called_once_with('smtp.gmail.com', 587, timeout=8, local_hostname=smtp.call_args.kwargs['local_hostname'])
        smtp.return_value.starttls.assert_called_once()
        smtp.return_value.login.assert_called_once_with('sender@example.test', 'test-only')
        smtp.return_value.sendmail.assert_called_once()
        self.assertEqual(smtp.return_value.sendmail.call_args.args[1], ['owner@example.test'])

    @patch('apps.core.notifications.EmailMultiAlternatives.send', side_effect=OSError('Offline'))
    def test_failed_notification_does_not_undo_checkout(self, send):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.post('orders', checkout_data(self.summary()))
        self.assertEqual(response.status_code, 201)
        send.assert_called_once()
        self.assertEqual(Order.objects.count(), 1)
        self.assertFalse(self.cart.items.exists())
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 4)

    def test_cod_atomic_idempotent_and_due(self):
        data = checkout_data(self.summary('SHIP'))
        data.update(total='0.01', subtotal='0.01', discount='999999')
        first = self.post('orders', data)
        self.assertEqual(first.status_code, 201)
        self.assertEqual(first.data['total'], '420.25')
        self.assertEqual(first.data['payment_status'], 'pending')
        self.assertEqual(self.post('orders', data).status_code, 200)
        recovery = self.client.get(ROOT + 'orders/checkout/' + data['checkout_key'] + '/')
        self.assertEqual(recovery.data['order_number'], first.data['order_number'])
        self.assertEqual(self.post('orders', dict(data, notes='different')).status_code, 409)
        self.assertEqual(Order.objects.count(), 1)
        self.assertEqual(Payment.objects.get().method, 'cod')
        self.assertEqual(PaymentAttempt.objects.count(), 0)
        self.assertFalse(self.cart.items.exists())
        self.product.refresh_from_db()
        self.coupon.refresh_from_db()
        self.assertEqual((self.product.stock, self.coupon.times_used), (4, 1))
        self.assertEqual(self.post('payments/cod', {'order_id': first.data['id']}).status_code, 200)

    def test_bad_input_and_changed_quote(self):
        data = checkout_data(self.summary())
        for change in ({'notes': 'x' * 501}, {'payment_method': 'jazzcash'}, {'shipping_phone': 'ABC'},
                       {'shipping_address': ' '}, {'customer_email': 'bad'}, {'checkout_key': ''},
                       {'coupon_code': 'NOTREAL'}):
            self.assertEqual(self.post('orders', dict(data, **change)).status_code, 400)
        self.assertEqual(self.post('orders', dict(data, expected_total='0.01')).status_code, 409)
        self.product.price = 500
        self.product.save()
        changed = self.post('orders', data)
        self.assertEqual(changed.status_code, 409)
        self.assertEqual(changed.data['summary']['total'], '700.00')
        self.product.stock = 0
        self.product.save()
        self.assertEqual(self.post('orders', data).status_code, 400)
        self.assertFalse(Order.objects.exists())
        self.assertTrue(self.cart.items.exists())

    def test_coupon_and_invalid_product(self):
        self.coupon.minimum_order_amount = 9999
        self.coupon.save()
        self.assertEqual(self.post('cart/apply-coupon', {'code': 'SHIP'}).status_code, 400)
        self.assertEqual(self.client.get(ROOT + 'cart/summary/?coupon=SHIP').status_code, 400)
        self.assertEqual(self.post('cart', {'product_id': 99999}).status_code, 400)
        self.product.is_active = False
        self.product.save()
        self.assertEqual(self.client.get(ROOT + 'cart/summary/').status_code, 400)

    def test_discount_matches_order(self):
        self.coupon.discount_type = 'percentage'
        self.coupon.discount_value = 10
        self.coupon.save()
        quote = self.summary('SHIP')
        self.assertEqual(quote['discount'], '42.03')
        self.assertEqual(self.checkout('cod', 'SHIP').data['total'], quote['total'])

    def test_design_catalog_and_snapshot(self):
        bead = Bead.objects.create(name='Glass', stock=5, price='2.50', size_mm=7)
        chain = Chain.objects.create(name='Chain', stock=3, price='1200.00', thickness_mm=2)
        charm = Charm.objects.create(name='Pendant', stock=2, price='9.00')
        variant = CharmVariant.objects.create(charm=charm, color_name='Gold', color_hex='#ab1234')
        config = dict(selectedBeads=[bead.pk, bead.pk], selectedChain=chain.pk,
                      braceletLength=18.5, charmRingColor='silver',
                      selectedCharms=[dict(id=charm.pk, angle=1.75, variantId=variant.pk)])
        saved = self.post('customization/save', dict(name='Custom', config_json=config, total_price='0.01'))
        self.assertEqual(saved.data['total_price'], '1214.00')
        design_id = saved.data['id']
        CustomDesign.objects.filter(pk=design_id).update(total_price='0.01')
        self.assertEqual(self.post('cart/custom', {'custom_design_id': design_id}).status_code, 201)
        line = self.cart.items.get(custom_design_id=design_id)
        for quantity, status in [(2, 200), (3, 400)]:
            result = self.client.patch(ROOT + f'cart/items/{line.pk}/', {'quantity': quantity}, format='json')
            self.assertEqual(result.status_code, status)
        self.assertEqual(self.summary()['subtotal'], '2848.25')
        self.checkout('cod')
        snapshot = self.order.items.get(product=None)
        self.assertEqual(snapshot.product_price, Decimal('1214'))
        self.assertEqual(snapshot.customization['config']['selectedCharms'][0]['angle'], 1.75)
        self.assertEqual(snapshot.customization['config']['charmRingColor'], 'silver')
        bead.refresh_from_db()
        chain.refresh_from_db()
        charm.refresh_from_db()
        self.assertEqual((bead.stock, chain.stock, charm.stock), (1, 1, 0))

    def test_invalid_components(self):
        bead = Bead.objects.create(name='Glass', stock=1, price='2.50', size_mm=7)
        for config in ({}, {'selectedBeads': [bead.pk, bead.pk]}, {'selectedBeads': [True]},
                       {'selectedChain': 1234}, {'selectedCharms': [{'id': 3, 'variantId': 9}]},
                       {'selectedBeads': [bead.pk], 'braceletLength': 40}):
            self.assertEqual(self.post('customization/save', {'name': 'Test', 'config_json': config}).status_code, 400)

    def test_existing_order_is_preserved(self):
        old = Order.objects.create(user=self.user, subtotal=100, total=100, shipping_name='Buyer',
                                   shipping_city='Test', shipping_phone='03000000000')
        payment = Payment.objects.create(order=old, amount=100, method='jazzcash', status='succeeded')
        self.checkout('cod')
        payment.refresh_from_db()
        self.assertEqual(payment.status, 'succeeded')

    def test_atomic_rollback(self):
        data = checkout_data(self.summary('SHIP'))
        with patch('apps.orders.checkout.adjust_stock', side_effect=settlement.ValidationError('Stock changed')):
            self.assertEqual(self.post('orders', data).status_code, 400)
        self.assertFalse(Payment.objects.exists())
        self.assertFalse(Order.objects.exists())
        self.assertTrue(self.cart.items.exists())
        self.coupon.refresh_from_db()
        self.assertEqual(self.coupon.times_used, 0)

    @patch('apps.payments.safepay.request_data', side_effect=safepay.GatewayError('Safepay HTTP 401'))
    def test_unavailable_gateway_preserves_cart(self, gateway):
        raast.cache.clear()
        for method in ('safepay', 'raast'):
            self.assertEqual(self.post('orders', checkout_data(self.summary(), method)).status_code, 400)
        self.assertFalse(Order.objects.exists())
        self.assertTrue(self.cart.items.exists())
        self.assertEqual(gateway.call_count, 1)

    def test_missing_or_live_configuration(self):
        for settings in [dict(SAFEPAY_WEBHOOK_SECRET=''), dict(SAFEPAY_SECRET_KEY=''),
                         dict(SAFEPAY_ENVIRONMENT='production'), dict(SAFEPAY_BASE_URL='https://api.getsafepay.com'),
                         dict(FRONTEND_URL='https://shop.example.test@other.test')]:
            with override_settings(**settings):
                self.assertEqual(self.post('orders', checkout_data(self.summary(), 'safepay')).status_code, 400)
        self.assertFalse(Order.objects.exists())
        self.assertTrue(self.cart.items.exists())

    def test_ownership_and_legacy_routes(self):
        self.checkout()
        self.client.force_authenticate(User.objects.create_user('other@example.test', is_staff=True))
        self.assertEqual(self.post(self.path + '/checkout', {}).status_code, 404)
        self.assertEqual(self.client.get(ROOT + self.path + '/status/').status_code, 404)
        self.assertEqual(self.post('payments/verify/' + str(self.payment.pk), {'action': 'approve'}).status_code, 404)
        self.assertEqual(self.post('payments/jazzcash/callback', {'pp_TxnRefNo': self.payment.transaction_id}).status_code, 410)
        self.assertEqual(self.client.get(ROOT + 'payments/easypaisa/callback/').status_code, 410)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, 'pending')


@override_settings(**TEST_CONFIG)
class GatewayTests(TestCase):
    def setUp(self):
        self.addCleanup(raast.cache.clear)
        raast.cache.set(raast.capability_key(), {'CYBERSOURCE': True, 'RAAST': False})
        self.user = User.objects.create_user('buyer@example.test')
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.product = product()
        self.cart = Cart.objects.create(user=self.user)
        CartItem.objects.create(cart=self.cart, product=self.product)
        data = checkout_data(self.client.get(ROOT + 'cart/summary/').data['data'], 'safepay')
        result = self.client.post(ROOT + 'orders/', data, format='json')
        self.assertEqual(result.status_code, 201)
        self.order = Order.objects.get(pk=result.data['id'])
        self.payment = self.order.payment
        self.attempt = self.payment.attempts.get()
        self.url = ROOT + 'payments/safepay/' + self.order.order_number + '/'
        self.tracker = 'track_' + str(uuid4())
        self.money = {'currency': 'PKR', 'amount': 62025}
        self.ref = {'order_id': self.order.order_number}
        self.provider = dict(
            token=self.tracker, client='sec_sample', mode='payment', environment='sandbox',
            purchase_totals={'quote_amount': self.money.copy(), 'base_amount': self.money.copy()},
            state='TRACKER_STARTED', metadata={'order_id': {'value': self.order.order_number}},
        )

    def start(self):
        return self.client.post(self.url + 'checkout/', {}, format='json')

    def attach(self):
        self.attempt.tracker = self.tracker
        self.attempt.save()

    def event(self, kind='payment.succeeded', **overrides):
        data = dict(tracker=self.tracker, state='TRACKER_ENDED', metadata=self.ref, **self.money)
        data.update(overrides)
        return dict(type=kind, version='2.0.0', merchant_api_key='sec_sample',
                    token='evt_' + str(uuid4()), data=data)

    def notify(self, event, signature=None):
        raw = json.dumps(event).encode()
        if signature is None:
            signature = hmac.new(b'test-webhook', raw, hashlib.sha512).hexdigest()
        return APIClient().post(WEBHOOK, raw, content_type='application/json', HTTP_X_SFPY_SIGNATURE=signature)

    @patch('apps.payments.safepay.request_data')
    def test_checkout_and_reuse_on_timeout(self, gateway):
        gateway.side_effect = [{'tracker': self.provider}, safepay.GatewayError('timeout'),
                               {'tracker': self.provider}, 'test+token==']
        self.assertEqual(self.start().status_code, 503)
        self.assertEqual(self.payment.attempts.get().tracker, self.tracker)
        result = self.start()
        self.assertEqual(result.status_code, 200)
        self.assertEqual(gateway.call_args_list[0].args[2]['amount'], 62025)
        self.assertEqual(gateway.call_args_list[0].args[2]['metadata'],
                         {'source': 'hosted', 'order_id': self.order.order_number})
        self.assertEqual(gateway.call_args_list[2].args[0], 'GET')
        url = urlsplit(result.data['checkout_url'])
        self.assertEqual((url.hostname, url.path), ('sandbox.api.getsafepay.com', '/embedded/'))
        params = parse_qs(url.query)
        self.assertEqual(params['tbt'], ['test+token=='])
        self.assertEqual(params['tracker'], [self.tracker])
        self.assertTrue(params['redirect_url'][0].startswith('https://shop.example.test/payment/return/'))
        self.assertNotIn('test-only', result.data['checkout_url'])
        self.assertEqual(Order.objects.count(), 1)
        self.assertEqual(PaymentAttempt.objects.count(), 1)

    @patch('apps.payments.safepay.request_data')
    def test_unsafe_hosted_url_rejected(self, gateway):
        gateway.side_effect = [{'tracker': self.provider}, 'valid-token']
        with patch('apps.payments.safepay.SANDBOX', 'https://wrong.example.test'), override_settings(
            SAFEPAY_BASE_URL='https://wrong.example.test'
        ):
            self.assertEqual(self.start().status_code, 503)

    @patch('apps.payments.safepay.requests.request', side_effect=requests.Timeout)
    def test_network_timeout(self, request):
        self.assertEqual(self.start().status_code, 503)
        self.assertEqual(request.call_count, 1)
        self.assertFalse(request.call_args.kwargs['allow_redirects'])
        self.assertEqual(self.payment.attempts.get().status, 'failed')
        self.assertEqual(self.order.status, 'pending')

    @patch('apps.payments.safepay.request_data')
    def test_bad_response(self, gateway):
        for bad in (None, {'tracker': {}}, {'tracker': dict(self.provider, token='https://other.test')},
                    {'tracker': dict(self.provider, token='track_')}):
            gateway.return_value = bad
            self.assertEqual(self.start().status_code, 503)
        self.assertEqual(Order.objects.count(), 1)

    @patch('apps.payments.safepay.request_data')
    def test_wrong_environment_flagged(self, gateway):
        gateway.return_value = {'tracker': dict(self.provider, environment='production')}
        self.assertEqual(self.start().status_code, 503)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, 'review')
        self.assertTrue(self.payment.reconciliation_issue)

    def test_interrupted_worker_requires_review(self):
        self.attempt.initializing = True
        self.attempt.initialization_started_at = timezone.now() - timedelta(minutes=3)
        self.attempt.save()
        settlement.expire(self.payment.pk)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, 'review')

    @patch('apps.payments.safepay.request_data')
    def test_reporter_flat_response_and_charge(self, gateway):
        self.attach()
        response = dict(self.provider, state='TRACKER_ENDED', client={'api_key': 'sec_sample'},
                        charge={'token': 'ch_sample', 'tracker': self.tracker, 'amount': self.money})
        gateway.return_value = response
        self.assertEqual(self.client.get(self.url + 'status/').data['payment_status'], 'succeeded')
        self.attempt.refresh_from_db()
        self.assertEqual(self.attempt.charge_reference, 'ch_sample')

    @patch('apps.payments.safepay.request_data')
    def test_missing_order_metadata_and_wrong_report_amount(self, gateway):
        self.attach()
        for change in [{'metadata': {}}, {'purchase_totals': {'quote_amount': {'amount': 1, 'currency': 'PKR'}}}]:
            gateway.return_value = dict(self.provider, state='TRACKER_ENDED', **change)
            self.assertEqual(self.notify(self.event()).status_code, 409)
            self.order.refresh_from_db()
            self.assertEqual(self.order.status, 'pending')

    @patch('apps.payments.safepay.request_data')
    def test_no_duplicate_tracker_while_initializing(self, gateway):
        self.attempt.initializing = True
        self.attempt.initialization_started_at = timezone.now()
        self.attempt.save()
        self.assertEqual(self.start().status_code, 400)
        gateway.assert_not_called()

    @override_settings(SAFEPAY_RAAST_ENABLED=True)
    @patch('apps.payments.safepay.request_data')
    def test_raast_qr_rtp_and_recovery(self, gateway):
        self.payment.gateway_response = {'intent': 'RAAST'}
        self.payment.save()
        raast.cache.set(raast.capability_key(), {'RAAST': True})
        self.provider['intent'] = 'RAAST'
        expires = int(timezone.now().timestamp()) + 900
        qr = dict(self.provider, raast_payment={'kind': 'DYNAMIC_QR', 'status': 'INITIATED',
                  'expires_at': {'seconds': expires}, 'qr_code': {'code': 'test-qr'}})
        url = self.url + 'raast/'
        gateway.side_effect = [{'tracker': self.provider, 'capabilities': {'RAAST': True}},
                               'token', {'tracker': qr}]
        result = self.client.post(url, {}, format='json')
        self.assertEqual(result.data['raast']['qr'], 'test-qr')
        self.assertEqual(gateway.call_args.args[2]['payload']['raast']['kind'], 'DYNAMIC_QR')
        self.assertNotIn('payer', gateway.call_args.args[2]['payload']['raast'])
        rtp = dict(self.provider, raast_payment={'kind': 'RTP', 'status': 'INITIATED',
                   'expires_at': {'seconds': expires}})
        gateway.side_effect = [self.provider, 'token', {'tracker': qr}, 'token', {'tracker': rtp}]
        payer = {'identifier_kind': 'RAAST_ID', 'identifier': '03001234567'}
        result = self.client.post(url, payer, format='json')
        self.assertEqual(result.data['raast']['kind'], 'RTP')
        self.assertEqual(gateway.call_args.args[2]['action'], 'CREATE_RAAST_PAYMENT')
        self.payment.refresh_from_db()
        self.assertNotIn(payer['identifier'], str(self.payment.gateway_response))
        gateway.side_effect = [self.provider, 'token', {'tracker': rtp}]
        self.assertEqual(self.client.post(url, {}, format='json').data['raast']['kind'], 'RTP')
        self.assertEqual(self.payment.attempts.count(), 1)
        rtp['raast_payment']['status'] = 'REJECTED'
        gateway.side_effect = ['token', {'tracker': rtp}]
        self.assertEqual(self.client.get(self.url + 'status/').data['payment_status'], 'failed')

    def test_raast_identifier_and_qr_expiry(self):
        self.assertEqual(raast.validate_payer({'identifier_kind': 'IBAN',
                         'identifier': 'PK36SCBL0000001123456702'})['identifier_kind'], 'IBAN')
        self.payment.gateway_response = {'intent': 'RAAST', 'raast': {
            'kind': 'DYNAMIC_QR', 'status': 'INITIATED', 'expires_at': 1, 'qr': 'test'}}
        self.assertEqual(raast.current_rail(self.payment)['status'], 'EXPIRED')
        self.assertIsNone(raast.current_rail(self.payment)['qr'])

    def test_verified_raast_alert_only_after_settlement(self):
        self.payment.gateway_response = {'intent': 'RAAST'}
        self.payment.save()
        self.attach()
        self.assertFalse(mail.outbox)
        with self.captureOnCommitCallbacks(execute=True):
            settlement.record_report(self.attempt.pk, safepay.Report('TRACKER_ENDED'))
            settlement.record_report(self.attempt.pk, safepay.Report('TRACKER_ENDED'))
        email, = mail.outbox
        self.assertIn('Raast - Payment verified', email.body)
        self.assertEqual(email.to, ['owner@example.test'])

    @override_settings(**RESEND_CONFIG)
    @patch('apps.core.notifications.requests.post')
    @patch('apps.payments.safepay.request_data')
    def test_verified_card_sends_two_emails_once(self, gateway, post):
        self.attach()
        post.return_value.status_code = 200
        post.return_value.json.side_effect = [{'id': 'owner-id'}, {'id': 'customer-id'}]
        gateway.return_value = {'tracker': dict(self.provider, state='TRACKER_ENDED')}
        event = self.event()
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.notify(event).status_code, 200)
            self.assertEqual(self.notify(event).status_code, 200)
        assert_order_emails(self, post, self.order, 'Payment verified')
        self.assertIn('Safepay', post.call_args.kwargs['json']['html'])

    @override_settings(**RESEND_CONFIG)
    @patch('apps.core.notifications.requests.post')
    def test_verified_raast_sends_two_emails_once(self, post):
        self.payment.gateway_response = {'intent': 'RAAST'}
        self.payment.save()
        self.attach()
        post.return_value.status_code = 200
        post.return_value.json.side_effect = [{'id': 'owner-id'}, {'id': 'customer-id'}]
        report = safepay.Report('TRACKER_ENDED')
        with self.captureOnCommitCallbacks(execute=True):
            settlement.record_report(self.attempt.pk, report)
            settlement.record_report(self.attempt.pk, report)
        assert_order_emails(self, post, self.order, 'Payment verified')
        self.assertIn('Raast', post.call_args.kwargs['json']['html'])

    def test_bad_webhooks(self):
        self.attach()
        for sig in ['', '0' * 128]:
            self.assertEqual(self.notify(self.event(), sig).status_code, 400)
        for changes in [{'amount': 1}, {'currency': 'USD'}, {'metadata': {'order_id': 'wrong'}},
                        {'state': 'TRACKER_STARTED'}, {'environment': 'production'}]:
            self.assertEqual(self.notify(self.event(**changes)).status_code, 400)
        self.assertEqual(self.notify(self.event(tracker='track_unknown')).status_code, 404)
        self.assertEqual(self.notify({'type': 'unknown'}).status_code, 400)
        self.assertFalse(PaymentEvent.objects.exists())
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, 'pending')

    @patch('apps.payments.safepay.request_data')
    def test_success_and_stale_webhooks(self, gateway):
        self.attach()
        event = self.event()
        gateway.return_value = {'tracker': dict(self.provider, state='TRACKER_ENDED')}
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.notify(event).status_code, 200)
            self.assertEqual(self.notify(event).status_code, 200)
        email, = mail.outbox
        self.assertEqual(email.to, ['owner@example.test'])
        self.assertIn('Safepay - Payment verified', email.body)
        self.assertEqual(gateway.call_count, 1)
        gateway.return_value = {'tracker': self.provider}
        self.assertEqual(self.notify(self.event('payment.failed', state='TRACKER_ENROLLED')).status_code, 200)
        self.assertEqual(PaymentEvent.objects.count(), 2)
        self.payment.refresh_from_db()
        self.order.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual((self.order.status, self.payment.status, self.product.stock), ('paid', 'succeeded', 4))

    @patch('apps.payments.safepay.request_data')
    def test_redirect_alone_cannot_pay(self, gateway):
        self.attach()
        gateway.return_value = {'tracker': self.provider}
        with self.captureOnCommitCallbacks(execute=True):
            result = self.client.get(self.url + 'status/?status=success&paid=true')
        self.assertFalse(mail.outbox)
        self.assertEqual(result.data['payment_status'], 'pending')
        self.assertEqual(self.notify(self.event()).status_code, 503)
        self.assertFalse(PaymentEvent.objects.exists())
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, 'pending')

    @patch('apps.payments.safepay.request_data')
    def test_report_mismatch(self, gateway):
        self.attach()
        gateway.return_value = {'tracker': dict(self.provider, state='TRACKER_ENDED', client='sec_other')}
        self.assertEqual(self.notify(self.event()).status_code, 409)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, 'review')
        self.assertFalse(self.payment.completed_at)

    @patch('apps.payments.safepay.request_data')
    def test_cancel_retry_and_duplicate_success(self, gateway):
        self.attach()
        gateway.return_value = {'tracker': dict(self.provider, state='TRACKER_CANCELLED')}
        self.assertEqual(self.client.get(self.url + 'status/').data['payment_status'], 'cancelled')
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 5)
        new_tracker = 'track_' + str(uuid4())
        gateway.side_effect = [gateway.return_value, {'tracker': dict(self.provider, token=new_tracker)}, 'token']
        self.assertEqual(self.start().status_code, 200)
        self.assertEqual(self.payment.attempts.count(), 2)
        new = self.payment.attempts.first()
        settlement.record_report(new.pk, safepay.Report('TRACKER_ENDED'))
        settlement.record_report(self.attempt.pk, safepay.Report('TRACKER_ENDED'))
        self.payment.refresh_from_db()
        self.assertIn('More than one', self.payment.reconciliation_issue)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 4)

    @patch('apps.payments.safepay.request_data')
    def test_failure_and_refund(self, gateway):
        self.attach()
        gateway.return_value = {'tracker': self.provider}
        self.assertEqual(self.notify(self.event('payment.failed', state='TRACKER_ENROLLED')).status_code, 200)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, 'failed')
        gateway.return_value = {'tracker': dict(self.provider, state='TRACKER_ENDED')}
        self.assertEqual(self.notify(self.event()).status_code, 200)
        gateway.return_value = {'tracker': dict(self.provider, state='TRACKER_REFUNDED')}
        self.assertEqual(self.notify(self.event('payment.refunded', state='TRACKER_REFUNDED', refund_amount=62025)).status_code, 200)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, 'refunded')

    def test_expired_release_and_late_payment(self):
        self.order.reserved_until = timezone.now() - timedelta(minutes=1)
        self.order.save()
        call_command('reconcile_safepay', verbosity=0)
        settlement.expire(self.payment.pk)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 5)
        self.attach()
        settlement.record_report(self.attempt.pk, safepay.Report('TRACKER_ENDED'))
        self.order.refresh_from_db()
        self.payment.refresh_from_db()
        self.assertEqual((self.payment.status, self.order.status), ('review', 'pending'))


@override_settings(**TEST_CONFIG)
class ConcurrencyTests(TransactionTestCase):
    def test_simultaneous_checkout(self):
        from apps.orders.checkout import place_order
        from apps.orders.serializers import CreateOrderSerializer
        from apps.orders.pricing import quote
        from types import SimpleNamespace

        user = User.objects.create_user('buyer@example.test')
        cart = Cart.objects.create(user=user)
        item = product()
        CartItem.objects.create(cart=cart, product=item)
        serializer = CreateOrderSerializer(data=checkout_data(quote(cart)[2]))
        serializer.is_valid(raise_exception=True)
        barrier = Barrier(2)

        def submit():
            close_old_connections()
            try:
                barrier.wait(timeout=5)
                order, created = place_order(SimpleNamespace(user=user), serializer.validated_data, lambda request: cart)
                return order.pk, created
            finally:
                connections.close_all()

        with ThreadPoolExecutor(2) as pool:
            first, second = list(pool.map(lambda _: submit(), range(2)))
        self.assertEqual(first[0], second[0])
        self.assertNotEqual(first[1], second[1])
        item.refresh_from_db()
        self.assertEqual(item.stock, 4)
        self.assertEqual(Payment.objects.count(), 1)
