"""
Serializers for Cart and Order.
"""

from rest_framework import serializers
from .models import Cart, CartItem, Order, OrderItem
from apps.products.models import Product
from apps.payments.models import Payment
from .pricing import price_lines
from .legacy import historical_parts, legacy_id, original_design
from .snapshots import VERSION
from apps.customization.models import CustomDesign


# =============================================================================
# CART SERIALIZERS
# =============================================================================

def _resolve_design_details(snapshot):
    config = snapshot['config']
    details = {'bracelet_length_cm': config.get('braceletLength'), 'bead_count': snapshot['bead_count'],
               'charm_count': len(config['selectedCharms']), 'total_price': snapshot['unit_price'],
               'beads': [], 'charms': []}
    for part in snapshot['components']:
        kind = part['kind']
        if kind in ('bead', 'charm'):
            details[kind + 's'].append({'name': part['name'], 'count': part['quantity'],
                                        'price_each': part['price'], 'subtotal': part['subtotal']})
        elif kind == 'chain':
            details['chain'] = {'name': part['name'], 'price': part['price']}
        elif kind == 'selectedMaterial':
            details['material'] = part['name']
            details['material_price'] = part['price']
        elif kind == 'selectedColor':
            details['color'] = {'name': part['name'], 'hex': part['hex_code']}
    return details


class CartItemSerializer(serializers.ModelSerializer):
    """Serializer for cart items — handles both regular products and custom designs."""
    item_type = serializers.SerializerMethodField()
    product_name = serializers.SerializerMethodField()
    product_price = serializers.SerializerMethodField()
    original_price = serializers.SerializerMethodField()
    product_image = serializers.SerializerMethodField()
    product_slug = serializers.SerializerMethodField()
    is_on_sale = serializers.SerializerMethodField()
    discount_percent = serializers.SerializerMethodField()
    subtotal = serializers.SerializerMethodField()
    design_details = serializers.SerializerMethodField()

    class Meta:
        model = CartItem
        fields = [
            'id', 'item_type', 'product', 'custom_design',
            'product_name', 'product_price', 'original_price',
            'product_image', 'product_slug', 'is_on_sale', 'discount_percent',
            'quantity', 'subtotal', 'design_details',
        ]
        read_only_fields = ['id']

    def get_item_type(self, obj):
        return 'custom_design' if obj.custom_design_id else 'product'

    def get_product_name(self, obj):
        if obj.custom_design:
            return obj.snapshot.get('name', obj.custom_design.name)
        return obj.product.name if obj.product else ''

    def get_product_price(self, obj):
        if obj.custom_design:
            return str(obj.custom_design.total_price)
        return str(obj.product.final_price) if obj.product else '0'

    def get_original_price(self, obj):
        if obj.custom_design:
            return str(obj.custom_design.total_price)
        return str(obj.product.price) if obj.product else '0'

    def get_product_image(self, obj):
        request = self.context.get('request')
        if obj.custom_design and obj.snapshot.get('preview'):
            return f'/cart/previews/{obj.pk}/'
        if obj.custom_design and obj.custom_design.preview_key:
            return f'/customization/previews/{obj.custom_design_id}/'
        if obj.custom_design and obj.custom_design.preview_image:
            if request:
                return request.build_absolute_uri(obj.custom_design.preview_image.url)
            return obj.custom_design.preview_image.url
        if obj.product and obj.product.image:
            if request:
                return request.build_absolute_uri(obj.product.image.url)
            return obj.product.image.url
        return None

    def get_product_slug(self, obj):
        return obj.product.slug if obj.product else None

    def get_is_on_sale(self, obj):
        return obj.product.is_on_sale if obj.product else False

    def get_discount_percent(self, obj):
        return str(obj.product.discount_percent) if obj.product and obj.product.discount_percent else '0'

    def get_subtotal(self, obj):
        return str(obj.subtotal)

    def get_design_details(self, obj):
        if obj.custom_design and not self.context.get('summary') and not self.context.get('unavailable'):
            return _resolve_design_details(obj.custom_snapshot)
        return None


class CartSerializer(serializers.ModelSerializer):
    """Serializer for cart."""
    items = serializers.SerializerMethodField()
    total_items = serializers.ReadOnlyField()
    total_price = serializers.SerializerMethodField()

    class Meta:
        model = Cart
        fields = ['id', 'items', 'total_items', 'total_price', 'updated_at']

    def get_items(self, obj):
        try:
            lines = price_lines(obj)
        except serializers.ValidationError as exc:
            # Keep unavailable items visible so customers can remove them.
            self.availability_error = str(exc.detail[0])
            self.context['unavailable'] = True
            return CartItemSerializer(obj.items.select_related('product', 'custom_design'),
                                      many=True, context=self.context).data
        self.cart_total = sum(line.subtotal for line in lines)
        return CartItemSerializer([line.item for line in lines], many=True, context=self.context).data

    def get_total_price(self, obj):
        return str(getattr(self, 'cart_total', 0))

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if hasattr(self, 'availability_error'):
            data['availability_error'] = self.availability_error
        return data


class AddToCartSerializer(serializers.Serializer):
    """Serializer for adding items to cart."""
    product_id = serializers.IntegerField(min_value=1, max_value=2147483647)
    quantity = serializers.IntegerField(min_value=1, max_value=100, default=1)

    def validate_product_id(self, value):
        try:
            product = Product.objects.get(id=value, is_active=True)
            if product.stock <= 0:
                raise serializers.ValidationError("Product is out of stock")
        except Product.DoesNotExist:
            raise serializers.ValidationError("Product not found")
        return value


class AddCustomDesignToCartSerializer(serializers.Serializer):
    """Serializer for adding a saved custom design to cart."""
    custom_design_id = serializers.IntegerField(min_value=1, max_value=2147483647)
    replace_item_id = serializers.IntegerField(min_value=1, max_value=2147483647, required=False)
    quantity = serializers.IntegerField(min_value=1, max_value=100, default=1)


class UpdateCartItemSerializer(serializers.Serializer):
    """Serializer for updating cart item quantity."""
    quantity = serializers.IntegerField(min_value=1, max_value=100)


# =============================================================================
# ORDER SERIALIZERS
# =============================================================================

class OrderItemSerializer(serializers.ModelSerializer):
    """Serializer for order items."""
    subtotal = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    product_image = serializers.SerializerMethodField()
    customization = serializers.SerializerMethodField()

    class Meta:
        model = OrderItem
        fields = ['id', 'product_name', 'product_price', 'quantity', 'subtotal', 'product_image', 'customization']

    def has_saved_preview(self, obj):
        if not hasattr(obj, '_saved_preview'):
            obj._saved_preview = bool(original_design(obj, self.context.get('legacy_designs')))
        return obj._saved_preview

    def get_product_image(self, obj):
        if obj.image_key or self.has_saved_preview(obj):
            return f'/orders/images/{obj.pk}/'
        return None

    @staticmethod
    def public_component(part):
        visual = part.get('visual')
        color = visual.get('color') if isinstance(visual, dict) else None
        return {**{k: part.get(k) for k in ('name', 'kind', 'quantity', 'price', 'subtotal', 'total')},
                'color': color.get('name') if isinstance(color, dict) else None}

    def get_customization(self, obj):
        data = obj.customization
        if not isinstance(data, dict) or not data:
            return None
        config = data.get('config')
        if not isinstance(config, dict):
            config = data
        parts = historical_parts(obj)
        beads = config.get('selectedBeads', config.get('bead_ids'))
        charms = config.get('selectedCharms', [])
        return {
            'legacy': 'version' not in data,
            'can_view_3d': bool(data.get('version') == VERSION and data.get('complete')
                                and data.get('layout') == 'bracelet-scene-v1'),
            'reference': data.get('design_id') if type(data.get('design_id')) is int else None,
            'saved_preview': self.has_saved_preview(obj),
            'bead_count': len(beads) if isinstance(beads, list) else None,
            'length': config.get('braceletLength'),
            'ring_color': config.get('charmRingColor'),
            'charms': [{k: charm.get(k) for k in ('angle', 'variantColor')}
                       for charm in charms if isinstance(charm, dict)] if isinstance(charms, list) else [],
            'components': [
                self.public_component(part)
                for part in parts if isinstance(part, dict) and part.get('name')
            ],
        }


class OrderListSerializer(serializers.ListSerializer):
    def to_representation(self, data):
        orders = list(data)
        ids = {legacy_id(item) for order in orders for item in order.items.all()}
        ids.discard(None)
        if ids:
            self.context['legacy_designs'] = CustomDesign.objects.filter(
                user_id__in={order.user_id for order in orders}, status=CustomDesign.STATUS_ORDERED
            ).in_bulk(ids)
        return super().to_representation(orders)


class OrderSerializer(serializers.ModelSerializer):
    """Serializer for orders."""
    items = OrderItemSerializer(many=True, read_only=True)
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    payment_method = serializers.SerializerMethodField()
    payment_status = serializers.SerializerMethodField()
    payment_amount = serializers.DecimalField(source='payment.amount', max_digits=10, decimal_places=2,
                                              read_only=True, allow_null=True)
    can_retry = serializers.SerializerMethodField()
    requires_review = serializers.SerializerMethodField()

    class Meta:
        model = Order
        list_serializer_class = OrderListSerializer
        fields = [
            'id', 'order_number', 'status', 'status_display',
            'payment_method', 'payment_status', 'payment_amount', 'can_retry', 'requires_review',
            'discount', 'coupon_code', 'reserved_until',
            'shipping_name', 'shipping_address', 'shipping_city', 'shipping_phone',
            'subtotal', 'shipping_cost', 'total',
            'notes', 'items', 'created_at'
        ]
        read_only_fields = ['id', 'order_number', 'subtotal', 'total', 'created_at']

    def get_payment_method(self, obj):
        payment = getattr(obj, 'payment', None)
        if payment and payment.method == Payment.Method.SAFEPAY and payment.gateway_response.get('intent') == 'RAAST':
            return 'raast'
        return payment.method if payment else None

    def get_payment_status(self, obj):
        return obj.payment.status if hasattr(obj, 'payment') else None

    def get_requires_review(self, obj):
        return bool(getattr(getattr(obj, 'payment', None), 'reconciliation_issue', ''))

    def get_can_retry(self, obj):
        payment = getattr(obj, 'payment', None)
        return bool(payment and payment.method == Payment.Method.SAFEPAY
                   and obj.status == Order.Status.PENDING and not payment.reconciliation_issue
                   and payment.status in (Payment.Status.PENDING, Payment.Status.FAILED,
                                          Payment.Status.CANCELLED, Payment.Status.EXPIRED))


class CreateOrderSerializer(serializers.Serializer):
    """Serializer for creating order from cart."""
    shipping_name = serializers.CharField(max_length=100)
    shipping_address = serializers.CharField(max_length=255)
    shipping_city = serializers.CharField(max_length=100)
    shipping_phone = serializers.RegexField(r'^\+?[0-9][0-9 ()-]{6,19}$', max_length=20)
    customer_email = serializers.EmailField(max_length=254)
    notes = serializers.CharField(max_length=500, required=False, allow_blank=True, default='')
    coupon_code = serializers.CharField(max_length=50, required=False, allow_blank=True, default='')
    payment_method = serializers.ChoiceField(choices=[Payment.Method.COD, Payment.Method.SAFEPAY, 'raast'])
    checkout_key = serializers.UUIDField()
    quote_id = serializers.RegexField(r'^[a-f0-9]{64}$')
    expected_total = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=0)

    def validate_shipping_phone(self, value):
        if not 7 <= sum(c.isdigit() for c in value) <= 15:
            raise serializers.ValidationError('Enter a valid phone number.')
        return value
