import time
from unittest.mock import patch

from django.contrib.auth.hashers import make_password
from django.test import override_settings
from google.auth.exceptions import TransportError
from rest_framework.test import APITestCase

from apps.customization.models import CustomDesign
from apps.orders.models import Cart, CartItem, Order
from apps.payments.models import Payment
from apps.products.models import Product
from .google_login import GoogleThrottle
from .models import GoogleIdentity, PasswordResetCode, User


ORIGIN = 'http://localhost:3000'
CLIENT_ID = 'test.apps.googleusercontent.com'
EMAIL = 'customer@example.com'
PASSWORD = 'Test-account-123!'
AUTH = '/api/v1/auth/'


@override_settings(GOOGLE_CLIENT_ID=CLIENT_ID, CORS_ALLOWED_ORIGINS=[ORIGIN])
class GoogleLoginTests(APITestCase):
    def setUp(self):
        GoogleThrottle.cache.clear()
        self.addCleanup(GoogleThrottle.cache.clear)
        verifier = patch('apps.accounts.google_login.id_token.verify_oauth2_token')
        self.verify = verifier.start()
        self.addCleanup(verifier.stop)
        self.client.credentials(HTTP_ORIGIN=ORIGIN, HTTP_X_FLAIRCHARMZ_AUTH='google',
                                HTTP_X_GUEST_CART='guest-test')
        self.claims = {
            'iss': 'https://accounts.google.com', 'aud': CLIENT_ID,
            'exp': int(time.time()) + 3600, 'sub': 'google-123',
            'email': EMAIL, 'email_verified': True, 'given_name': 'Aisha',
        }

    def challenge(self):
        response = self.client.post(AUTH + 'google/nonce/', {}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertIn('no-store', response['Cache-Control'])
        return response.data['nonce']

    def exchange(self, password=None, nonce=None, **claims):
        self.verify.return_value = {**self.claims, 'nonce': nonce or self.challenge(), **claims}
        data = {'credential': 'mock-credential'}
        if password is not None:
            data['password'] = password
        response = self.client.post(AUTH + 'google/', data, format='json')
        self.assertIn('no-store', response['Cache-Control'])
        return response

    def test_email_registration_and_duplicate_prevention(self):
        registration = {'email': EMAIL.upper(), 'first_name': 'Aisha', 'last_name': 'Ali',
                        'password': PASSWORD, 'password_confirm': PASSWORD}
        self.assertEqual(self.client.post(AUTH + 'register/', registration, format='json').status_code, 201)
        registration['email'] = EMAIL
        self.assertEqual(self.client.post(AUTH + 'register/', registration, format='json').status_code, 400)
        self.assertEqual(self.exchange().status_code, 409)
        self.assertEqual(User.objects.count(), 1)

    def test_expired_challenge_and_cross_origin_replay(self):
        with patch('django.core.signing.time.time', return_value=time.time() - 601):
            expired = self.challenge()
        self.assertEqual(self.exchange(nonce=expired).status_code, 400)
        nonce = self.challenge()
        with self.settings(CORS_ALLOWED_ORIGINS=[ORIGIN, 'https://flaircharmz.com']):
            self.client.credentials(HTTP_ORIGIN='https://flaircharmz.com', HTTP_X_FLAIRCHARMZ_AUTH='google')
            self.assertEqual(self.exchange(nonce=nonce).status_code, 400)
        self.assertFalse(User.objects.exists())

    def test_new_returning_customer_and_replay(self):
        nonce = self.challenge()
        result = self.exchange(nonce=nonce)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(self.verify.call_args.kwargs['audience'], CLIENT_ID)
        user = User.objects.get()
        self.assertFalse(user.has_usable_password())
        self.assertEqual(user.first_name, 'Aisha')
        self.assertEqual(self.exchange(nonce=nonce).status_code, 400)
        returning = self.exchange(email='changed@example.com')
        self.assertEqual(returning.data['user']['id'], user.pk)
        self.assertEqual(User.objects.count(), 1)
        self.assertEqual(self.exchange(sub='other').status_code, 400)
        self.assertEqual(GoogleIdentity.objects.count(), 1)

    def test_link_requires_password_and_preserves_data(self):
        user = User.objects.create_user(email=EMAIL.upper(), password=PASSWORD)
        design = CustomDesign.objects.create(user=user, name='Pearls', config_json={'beads': [1, 2]})
        order = Order.objects.create(user=user, subtotal=100, total=100)
        payment = Payment.objects.create(order=order, amount=100, method=Payment.Method.COD)
        product = Product.objects.create(name='Charm', stock=10, price=100)
        cart = Cart.objects.create(user=user)
        CartItem.objects.create(cart=cart, product=product, quantity=2)
        CartItem.objects.create(cart=cart, custom_design=design)
        guest = Cart.objects.create(session_id='guest-test')
        CartItem.objects.create(cart=guest, product=product, quantity=3)
        conflict = self.exchange()
        self.assertEqual(conflict.status_code, 409)
        self.assertTrue(conflict.data['link_required'])
        self.assertEqual(self.exchange(password='wrong').status_code, 400)
        self.assertFalse(GoogleIdentity.objects.exists())
        result = self.exchange(password=PASSWORD)
        self.assertEqual(result.data['user']['id'], user.pk)
        self.assertEqual(self.exchange().status_code, 200)
        self.assertEqual(cart.items.get(product=product).quantity, 5)
        self.assertEqual(cart.items.get(custom_design=design).quantity, 1)
        self.assertFalse(Cart.objects.filter(pk=guest.pk).exists())
        self.assertEqual(user.custom_designs.get().config_json, {'beads': [1, 2]})
        self.assertEqual(user.orders.get().payment.pk, payment.pk)
        self.client.credentials(HTTP_AUTHORIZATION='Bearer ' + result.data['access'])
        history = self.client.get('/api/v1/orders/')
        self.assertEqual(history.status_code, 200)
        self.assertEqual(history.data['results'][0]['order_number'], order.order_number)
        self.assertEqual(self.client.post(AUTH + 'login/', {
            'email': user.email, 'password': PASSWORD,
        }, format='json').status_code, 200)

    def test_invalid_claims_and_provider_errors(self):
        nonce = self.challenge()
        for invalid in [{'aud': 'wrong'}, {'exp': 0}, {'iss': 'wrong'}, {'sub': None},
                        {'email': None}, {'email_verified': False}, {'nonce': 'invalid'}]:
            with self.subTest(invalid=invalid):
                self.assertEqual(self.exchange(**{'nonce': nonce, **invalid}).status_code, 400)
        self.verify.side_effect = ValueError('invalid signature')
        self.assertEqual(self.exchange().status_code, 400)
        self.verify.side_effect = TransportError('unavailable')
        self.assertEqual(self.exchange().status_code, 503)
        self.assertFalse(User.objects.exists())

    def test_disabled_and_admin_accounts(self):
        user = User.objects.create_user(email=EMAIL, password=PASSWORD)
        for field in ('is_staff', 'is_superuser', 'is_active'):
            setattr(user, field, field != 'is_active')
            user.save()
            self.assertEqual(self.exchange(password=PASSWORD).status_code, 400)
            setattr(user, field, field == 'is_active')
        user.save()
        self.assertEqual(self.exchange(password=PASSWORD).status_code, 200)
        user.is_staff = True
        user.save()
        self.assertEqual(self.exchange().status_code, 400)

    def test_origin_and_configuration(self):
        self.client.credentials(HTTP_ORIGIN='https://evil.example', HTTP_X_FLAIRCHARMZ_AUTH='google')
        self.assertEqual(self.client.post(AUTH + 'google/nonce/', {}, format='json').status_code, 403)
        self.client.credentials(HTTP_ORIGIN=ORIGIN)
        self.assertEqual(self.client.post(AUTH + 'google/', {}, format='json').status_code, 403)
        self.client.credentials(HTTP_ORIGIN=ORIGIN, HTTP_X_FLAIRCHARMZ_AUTH='google')
        with self.settings(GOOGLE_CLIENT_ID=''):
            self.assertEqual(self.client.post(AUTH + 'google/nonce/', {}, format='json').status_code, 503)

    def test_refresh_logout_and_password_reset(self):
        result = self.exchange().data
        self.client.credentials(HTTP_AUTHORIZATION='Bearer ' + result['access'])
        self.assertEqual(self.client.get(AUTH + 'profile/').data['email'], EMAIL)
        refresh = self.client.post(AUTH + 'token/refresh/', {'refresh': result['refresh']}, format='json')
        self.assertEqual(refresh.status_code, 200)
        data = {'refresh': refresh.data.get('refresh', result['refresh'])}
        self.assertEqual(self.client.post(AUTH + 'logout/', data, format='json').status_code, 200)
        self.client.credentials()
        self.assertEqual(self.client.post(AUTH + 'token/refresh/', data, format='json').status_code, 401)
        PasswordResetCode.objects.create(user=User.objects.get(), code_hash=make_password('123456'))
        reset = {'email': EMAIL, 'code': '123456', 'new_password': PASSWORD}
        self.assertEqual(self.client.post(AUTH + 'password-reset/confirm/', reset, format='json').status_code, 200)
        login = {'email': EMAIL, 'password': PASSWORD}
        self.assertEqual(self.client.post(AUTH + 'login/', login, format='json').status_code, 200)
