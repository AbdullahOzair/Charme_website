from decimal import Decimal
from io import BytesIO
import json
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accessories.models import Bead, Charm, CharmVariant, Material
from apps.customization.models import CustomDesign
from apps.products.models import Product
from .inspection import inspection
from .models import Order, OrderItem


def picture(name='sample.png', color='red'):
    output = BytesIO()
    Image.new('RGB', (640, 640), color).save(output, 'PNG')
    return SimpleUploadedFile(name, output.getvalue(), content_type='image/png')


class OrderSnapshotTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        storage = override_settings(ORDER_MEDIA_ROOT=temp.name + '/private', MEDIA_ROOT=temp.name,
                                    CLOUDINARY_CLOUD_NAME=None)
        storage.enable()
        self.addCleanup(storage.disable)
        self.user = User.objects.create_user('owner@example.test')
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.a = Bead.objects.create(name='Pearl', price='50.25', stock=20, size_mm=8,
                                     use_real_photo=True, image=picture())
        self.b = Bead.objects.create(name='Glass', price='60.50', stock=10, size_mm=6)
        self.material = Material.objects.create(name='Silk', price_modifier='15.00')
        self.charm = Charm.objects.create(name='Heart', price='25.00', stock=5)
        self.variant = CharmVariant.objects.create(charm=self.charm, color_name='Blush',
                                                   image=picture('heart.png', 'pink'))

    def save(self, beads, name='Sweetheart', charms=None, preview=None):
        config = {'selectedBeads': beads, 'selectedCharms': charms or [], 'braceletLength': 17.5,
                  'selectedMaterial': self.material.pk, 'charmRingColor': 'silver'}
        payload = {'config_json': json.dumps(config), 'name': name}
        if preview is not None:
            payload['preview_image'] = preview
        return self.client.post('/api/v1/customization/save/', payload, format='multipart')

    def add(self, design, quantity=1):
        result = self.client.post('/api/v1/cart/custom/', {'custom_design_id': design, 'quantity': quantity},
                                  format='json')
        self.assertEqual(result.status_code, 201, result.data)
        return result.data

    def order(self):
        summary = self.client.get('/api/v1/cart/summary/').data['data']
        payload = dict(shipping_name='Buyer', shipping_city='Lahore', shipping_address='Sample road',
                       shipping_phone='03123456789', customer_email=self.user.email,
                       checkout_key=str(uuid4()), quote_id=summary['quote_id'],
                       expected_total=summary['total'], payment_method='cod')
        response = self.client.post('/api/v1/orders/', payload, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(self.client.post('/api/v1/orders/', payload, format='json').status_code, 200)
        self.assertEqual(Order.objects.count(), 1)
        self.assertEqual(response.data['total'], summary['total'])
        return response.data

    def test_mixed_order_preserves_positions_and_media(self):
        first = self.save([self.a.pk, self.b.pk, self.a.pk], preview=picture(),
                          charms=[{'id': self.charm.pk, 'variantId': self.variant.pk, 'angle': 1.3}])
        self.assertEqual(first.status_code, 201, first.data)
        second = self.save([self.a.pk, self.a.pk, self.b.pk], name='Second')
        cart = self.add(first.data['id'], 2)
        self.assertEqual(cart['items'][0]['design_details']['material_price'], '15.00')
        self.assertEqual(cart['items'][0]['subtotal'], '402.00')
        original = self.client.get('/api/v1' + cart['items'][0]['product_image'])
        preview = b''.join(original.streaming_content)
        self.assertLess(len(preview), 150 * 1024)
        self.assertEqual(Image.open(BytesIO(preview)).size, (512, 512))
        self.add(second.data['id'])
        product = Product.objects.create(name='Ready made', price='75.00', stock=1, image=picture())
        self.client.post('/api/v1/cart/', {'product_id': product.pk}, format='json')
        data = self.order()
        self.assertEqual(data['subtotal'], '653.00')
        order = Order.objects.get()
        first_line, second_line, standard = order.items.order_by('pk')
        self.assertEqual(first_line.customization['version'], 2)
        self.assertEqual(first_line.customization['subtotal'], '402.00')
        self.assertEqual(first_line.inventory['bead:' + str(self.a.pk)], 4)
        self.assertEqual(first_line.customization['components'][0]['total'], '201.00')
        self.assertEqual(standard.product_price, Decimal('75'))
        self.assertTrue(standard.image_key)
        self.assertNotEqual(first_line.customization['config']['selectedBeads'],
                            second_line.customization['config']['selectedBeads'])
        self.assertEqual(Bead.objects.get(pk=self.a.pk).stock, 14)
        self.assertEqual(Charm.objects.get(pk=self.charm.pk).stock, 3)
        original_view = inspection(first_line)
        self.assertEqual(original_view['charms'][0]['after'], 1)
        self.assertEqual(original_view['charms'][0]['variantColor'], 'Blush')
        self.assertEqual([b['name'] for b in original_view['viewer']['selectedBeads']], ['Pearl', 'Glass', 'Pearl'])
        self.assertEqual(first_line.customization['preview'], first_line.image_key)
        CustomDesign.objects.filter(pk=first.data['id']).update(name='Edited', config_json={})
        CustomDesign.objects.all().delete()
        Bead.objects.filter(pk=self.a.pk).update(price='99.00', name='Changed', image='', stock=0)
        product.delete()
        self.assertEqual(inspection(OrderItem.objects.get(pk=first_line.pk))['viewer'], original_view['viewer'])
        order.status = 'shipped'
        order.save()
        detail = self.client.get('/api/v1/orders/' + order.order_number + '/').data
        history = self.client.get('/api/v1/orders/').data['results'][0]
        self.assertEqual(detail, history)
        self.assertEqual(detail['status_display'], 'Shipped')
        self.assertEqual(detail['items'], data['items'])
        self.assertNotIn('inventory', str(detail))
        self.assertNotIn('order-media/', str(detail))
        self.assertNotIn('design_id', str(detail))
        self.assertTrue(detail['items'][0]['customization']['can_view_3d'])
        self.assertEqual(detail['payment_amount'], detail['total'])
        design_url = f'/api/v1/orders/items/{first_line.pk}/design/'
        view = self.client.get(design_url)
        self.assertEqual(view.status_code, 200)
        self.assertIn('no-store', view['Cache-Control'])
        self.assertEqual([b['name'] for b in view.data['selectedBeads']], ['Pearl', 'Glass', 'Pearl'])
        self.assertEqual(view.data['selectedCharms'][0]['variantColor'], 'Blush')
        self.assertNotIn('order-media/', str(view.data))
        texture_url = '/api/v1' + view.data['selectedBeads'][0]['texture']
        texture = self.client.get(texture_url)
        self.assertEqual(texture.status_code, 200)
        texture.close()
        self.assertEqual(self.client.get(f'/api/v1/orders/items/{first_line.pk}/media/999/').status_code, 404)
        url = '/api/v1' + detail['items'][0]['product_image']
        response = self.client.get(url)
        self.assertIn('no-store', response['Cache-Control'])
        self.assertEqual(b''.join(response.streaming_content), preview)
        self.client.force_authenticate(User.objects.create_user('other@example.test'))
        self.assertEqual(self.client.get(design_url).status_code, 404)
        self.assertEqual(self.client.get(texture_url).status_code, 404)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.get('/api/v1/orders/' + order.order_number + '/').status_code, 404)
        self.assertEqual(self.client.get('/api/v1' + first.data['preview_image_url']).status_code, 404)
        with self.assertRaises(ValueError):
            first_line.save()

    def test_cart_replacement_preserves_quantity(self):
        first = self.save([self.a.pk], preview=picture()).data
        cart = self.add(first['id'], 2)
        item = cart['items'][0]
        second = self.save([self.b.pk, self.b.pk], 'Replacement', preview=picture(color='blue')).data
        result = self.client.post('/api/v1/cart/custom/', {
            'custom_design_id': second['id'], 'replace_item_id': item['id'],
        }, format='json')
        self.assertEqual(result.status_code, 200)
        self.assertEqual(len(result.data['items']), 1)
        self.assertEqual(result.data['items'][0]['quantity'], 2)
        self.assertEqual(result.data['items'][0]['subtotal'], '272.00')
        self.order()
        line = OrderItem.objects.get()
        self.assertEqual(line.customization['config']['selectedBeads'], [self.b.pk, self.b.pk])
        self.assertEqual(line.image_key, CustomDesign.objects.get(pk=second['id']).preview_key)
        self.assertEqual(line.inventory, {f'bead:{self.b.pk}': 4})

    def test_preview_failure_and_ownership(self):
        self.assertEqual(self.save([self.a.pk], preview=SimpleUploadedFile('invalid.png', b'abc')).status_code, 400)
        with patch('apps.orders.media.store', side_effect=OSError):
            self.assertEqual(self.save([self.a.pk], preview=picture()).status_code, 400)
        self.assertFalse(CustomDesign.objects.exists())
        self.assertFalse(Order.objects.exists())
        design = self.save([self.a.pk], preview=picture()).data
        other = APIClient()
        other.force_authenticate(User.objects.create_user('other@example.test'))
        self.assertEqual(other.get('/api/v1' + design['preview_image_url']).status_code, 404)
        self.assertEqual(other.post('/api/v1/cart/custom/', {'custom_design_id': design['id']}).status_code, 404)
        self.add(design['id'])
        self.assertEqual(self.client.patch('/api/v1/customization/designs/%s/' % design['id'],
                                           {'name': 'New'}, format='json').status_code, 400)

    @override_settings(STORAGES={
        'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
        'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
    })
    def test_admin_permission_and_read_only_page(self):
        self.add(self.save([self.a.pk], preview=picture()).data['id'])
        self.order()
        item = OrderItem.objects.get()
        url = inspection(item)['image']
        self.client.force_login(User.objects.create_user('staff@example.test', is_staff=True))
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(User.objects.create_superuser('admin@example.test'))
        response = self.client.get(reverse('admin:orders_order_change', args=[item.order_id]))
        self.assertContains(response, 'View 3D Design')
        self.assertContains(response, 'Bead sequence')
        self.assertContains(response, 'data-viewer="/static/orders/viewer/viewer.js"')
        self.assertContains(response, 'Reset camera')
        self.assertContains(response, 'Full assembly sequence (1)')
        self.assertContains(response, 'See the numbered bead sequence on the order page')
        self.assertContains(response, 'Pearl')
        self.assertNotContains(response, 'bead:' + str(self.a.pk))
        media = self.client.get(url)
        self.assertEqual(media.status_code, 200)
        media.close()
        self.assertEqual(self.client.get(url.replace('/0.', '/99.')).status_code, 404)

    def test_compact_sequence_keeps_all_twenty_positions(self):
        from django.template.loader import render_to_string
        from .snapshots import finalize

        ids = [16] * 11 + [27] * 5 + [22] * 4
        parts = [
            {'kind': 'bead', 'id': pk, 'name': name, 'quantity': ids.count(pk), 'price': '15.00',
             'visual': {'id': pk, 'name': name, 'thumbnail': 'order-media/' + str(pk) * 32 + '.png'}}
            for pk, name in [(16, 'black crackle'), (27, 'blue marble'), (22, 'light pink crackle')]
        ]
        snapshot = finalize({
            'complete': True, 'config': {'selectedBeads': ids, 'selectedCharms': []},
            'components': parts,
        }, 1, Decimal('300.00'), '')
        line = OrderItem(pk=1, product_name='Bracelet', product_price=Decimal('300'), customization=snapshot)
        details = inspection(line)
        self.assertEqual([p['quantity'] for p in details['parts']], [11, 5, 4])
        self.assertEqual([b['id'] for b in details['viewer']['selectedBeads']], ids)
        with override_settings(DEBUG=True):
            page = render_to_string('admin/orders/item.html', details)
        self.assertEqual(page.count('<li title='), 20)
        self.assertIn('Full assembly sequence (20)', page)
        self.assertEqual(page.count('<tr>'), 4)
        self.assertNotIn('black crackle', page.split('class="design-fallback"')[1])
        self.assertEqual(line.customization, snapshot)

    def test_pre_migration_cart_uses_its_own_design(self):
        from .models import Cart, CartItem
        design = CustomDesign.objects.create(user=self.user, name='Earlier design',
                                             config_json={'selectedBeads': [self.a.pk]})
        line = CartItem.objects.create(cart=Cart.objects.create(user=self.user), custom_design=design)
        self.order()
        self.assertFalse(CartItem.objects.filter(pk=line.pk).exists())
        self.assertTrue(OrderItem.objects.get().customization['complete'])

    def test_legacy_order_recovers_only_its_matching_saved_preview(self):
        config = {'selectedBeads': [26] * 20, 'selectedCharms': [], 'charmRingColor': 'gold'}
        design = CustomDesign.objects.create(user=self.user, name='Design 28/12/2026',
                                             status=CustomDesign.STATUS_ORDERED, config_json=config,
                                             preview_image=picture())
        order = Order.objects.create(user=self.user, subtotal=300, shipping_cost=140, total=440)
        item = OrderItem.objects.create(
            order=order, product_name=design.name, product_price=300, inventory={'bead:26': 20},
            customization={'design_id': design.pk, 'config': config, 'components': [
                {'kind': 'bead', 'id': 26, 'name': 'dark green crackle', 'price': '15.00', 'quantity': 20},
            ]},
        )
        with self.assertNumQueries(4):
            history = self.client.get('/api/v1/orders/').data['results'][0]
        line = history['items'][0]
        self.assertEqual(history['total'], '440.00')
        self.assertEqual(line['customization']['components'][0]['subtotal'], '300.00')
        self.assertTrue(line['customization']['saved_preview'])
        admin = inspection(item)
        self.assertEqual(admin['parts'][0]['required'], 20)
        self.assertEqual(len(admin['sequence']), 20)
        self.assertNotIn('viewer', admin)
        url = '/api/v1' + line['product_image']
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertIn('no-store', response['Cache-Control'])
        response.close()
        other = User.objects.create_user('another@example.test')
        self.client.force_authenticate(other)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_authenticate(self.user)
        CustomDesign.objects.filter(pk=design.pk).update(config_json={'selectedBeads': [1]})
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertIsNone(inspection(item)['image'])
        self.assertEqual(OrderItem.objects.get().image_key, '')

    def test_legacy_fallback_and_query_count(self):
        for index in range(6):
            order = Order.objects.create(user=self.user, subtotal=50, total=50)
            item = OrderItem.objects.create(order=order, product_name='Legacy', product_price=50,
                                            customization={'config': {'selectedBeads': [1, 2, 1]},
                                                           'components': [{'id': 1, 'name': 'Pearl', 'kind': 'bead'}]})
        self.assertNotIn('viewer', inspection(item))
        self.assertEqual(inspection(item)['sequence'][0]['name'], 'Pearl')
        with self.assertNumQueries(3):
            result = self.client.get('/api/v1/orders/')
        self.assertEqual(result.data['results'][0]['items'][0]['customization']['bead_count'], 3)

    def test_order_filters_are_scoped_before_pagination(self):
        other = User.objects.create_user('other@example.test')
        old = Order.objects.create(user=self.user, subtotal=50, total=50, status='delivered')
        Order.objects.create(user=other, subtotal=50, total=50, status='delivered')
        for _ in range(13):
            Order.objects.create(user=self.user, subtotal=50, total=50, status='shipped')
        url = '/api/v1/orders/'
        self.assertEqual(self.client.get(url).data['count'], 14)
        self.assertEqual(self.client.get(url, {'status': 'shipped', 'page': 2}).data['count'], 13)
        filtered = self.client.get(url, {'search': old.order_number.lower(), 'status': 'delivered'})
        self.assertEqual(filtered.data['count'], 1)
        self.assertEqual(filtered.data['results'][0]['id'], old.pk)
        self.assertEqual(self.client.get(url, {'status': 'invalid'}).status_code, 400)
