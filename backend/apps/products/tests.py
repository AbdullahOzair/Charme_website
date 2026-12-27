from django.core.cache import caches
from django.test import TestCase
from apps.accessories.models import Charm
from .models import Product


class PublicCatalogTests(TestCase):
    def setUp(self):
        caches['catalog'].clear()
        self.product = Product.objects.create(name='Visible', price=1200, stock=4)
        Product.objects.create(name='Hidden', price=15, stock=2, is_active=False)

    def test_health_and_private_cache_policy(self):
        with self.assertNumQueries(0):
            self.assertEqual(self.client.get('/health/').json(), {'status': 'ok'})
        for path in ['orders/', 'cart/', 'auth/profile/', 'payments/safepay/capabilities/']:
            response = self.client.get('/api/v1/' + path)
            self.assertIn('no-store', response['Cache-Control'])

    def test_active_only_cache_and_invalidation(self):
        path = '/api/v1/catalog/'
        first = self.client.get(path)
        self.assertEqual(first.json()['count'], 1)
        self.assertIn('public', first['Cache-Control'])
        with self.assertNumQueries(0):
            self.assertEqual(self.client.get(path).json(), first.json())
        with self.captureOnCommitCallbacks(execute=True):
            self.product.stock = 0
            self.product.save()
        self.assertEqual(self.client.get(path).json()['results'][0]['stock'], 0)
        self.assertEqual(self.client.get(path + 'products/hidden/').status_code, 404)
        self.assertEqual(self.client.get(path + '?page=0').status_code, 400)

    def test_pagination_and_filters(self):
        for i in range(12):
            Product.objects.create(name=f'Item {i}', price=300, stock=1)
        path = '/api/v1/catalog/'
        self.assertEqual(len(self.client.get(path).json()['results']), 12)
        self.assertEqual(len(self.client.get(path + '?page=2').json()['results']), 1)
        self.assertEqual(self.client.get(path + '?min_price=500').json()['count'], 1)

    def test_assets_constant_query_count(self):
        for i in range(4):
            Charm.objects.create(name=f'Charm {i}', price=10, stock=3)
        with self.assertNumQueries(7):
            response = self.client.get('/api/v1/catalog/assets/', HTTP_ACCEPT_ENCODING='gzip')
        self.assertEqual(response['Content-Encoding'], 'gzip')
        with self.assertNumQueries(0):
            self.assertEqual(len(self.client.get('/api/v1/catalog/assets/').json()['charms']), 4)
