"""
Serializers for Cart and Order.
"""

from rest_framework import serializers
from .models import Cart, CartItem, Order, OrderItem
from apps.products.models import Product
from apps.payments.models import Payment
from .pricing import price_lines


# =============================================================================
# CART SERIALIZERS
# =============================================================================

def _resolve_design_details(design):
    """
    Parse config_json from a CustomDesign and return a human-readable
    breakdown of beads, chain, charms, length, and prices.
    """
    from apps.accessories.models import Bead, Chain, Charm, Material, ColorPalette
    from decimal import Decimal

    cfg = design.config_json if isinstance(design.config_json, dict) else {}
    details = {}

    # Bracelet length
    length = cfg.get('braceletLength')
    if length:
        details['bracelet_length_cm'] = length

    # Beads — entries are bead ids (accept {id:...} objects too, just in case)
    from collections import Counter

    def _ids(entries):
        out = []
        for e in entries or []:
            cid = e.get('id') if isinstance(e, dict) else e
            if cid is not None:
                out.append(cid)
        return out

    bead_ids = _ids(cfg.get('selectedBeads', []))
    if bead_ids:
        id_counts = Counter(bead_ids)
        beads_qs = Bead.objects.filter(id__in=id_counts.keys()).select_related('color', 'material')
        beads_info = []
        for bead in beads_qs:
            count = id_counts[bead.id]
            beads_info.append({
                'category': 'Bead',
                'name': bead.name,
                'count': count,
                'price_each': str(bead.price),
                'subtotal': str(bead.price * count),
                'color': bead.color.name if bead.color else None,
                'material': bead.material.name if bead.material else None,
            })
        details['beads'] = beads_info
        details['bead_count'] = len(bead_ids)

    # Chain
    chain_id = cfg.get('selectedChain')
    if chain_id:
        try:
            chain = Chain.objects.select_related('material').get(id=chain_id)
            details['chain'] = {
                'name': chain.name,
                'price': str(chain.price),
                'material': chain.material.name if chain.material else None,
            }
        except Chain.DoesNotExist:
            pass

    # Charms — entries may be bare ids (legacy) or {id, angle, variantId} objects
    charm_ids = _ids(cfg.get('selectedCharms', []))
    if charm_ids:
        id_counts = Counter(charm_ids)
        charms_qs = Charm.objects.filter(id__in=id_counts.keys())
        charms_info = []
        for charm in charms_qs:
            count = id_counts[charm.id]
            charms_info.append({
                'category': 'Charm',
                'name': charm.name,
                'count': count,
                'price_each': str(charm.price),
                'subtotal': str(charm.price * count),
            })
        details['charms'] = charms_info
        details['charm_count'] = len(charm_ids)

    # Material
    material_id = cfg.get('selectedMaterial')
    if material_id:
        try:
            material = Material.objects.get(id=material_id)
            details['material'] = material.name
        except Material.DoesNotExist:
            pass

    # Color
    color_id = cfg.get('selectedColor')
    if color_id:
        try:
            color = ColorPalette.objects.get(id=color_id)
            details['color'] = {'name': color.name, 'hex': color.hex_code}
        except ColorPalette.DoesNotExist:
            pass

    details['total_price'] = str(design.total_price)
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
            return obj.custom_design.name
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
            return _resolve_design_details(obj.custom_design)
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
    quantity = serializers.IntegerField(min_value=1, max_value=100, default=1)


class UpdateCartItemSerializer(serializers.Serializer):
    """Serializer for updating cart item quantity."""
    quantity = serializers.IntegerField(min_value=1, max_value=100)


# =============================================================================
# ORDER SERIALIZERS
# =============================================================================

class OrderItemSerializer(serializers.ModelSerializer):
    """Serializer for order items."""
    subtotal = serializers.ReadOnlyField()

    class Meta:
        model = OrderItem
        fields = ['id', 'product_name', 'product_price', 'quantity', 'subtotal', 'customization']


class OrderSerializer(serializers.ModelSerializer):
    """Serializer for orders."""
    items = OrderItemSerializer(many=True, read_only=True)
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    payment_method = serializers.SerializerMethodField()
    payment_status = serializers.SerializerMethodField()
    can_retry = serializers.SerializerMethodField()
    requires_review = serializers.SerializerMethodField()

    class Meta:
        model = Order
        fields = [
            'id', 'order_number', 'status', 'status_display',
            'payment_method', 'payment_status', 'can_retry', 'requires_review',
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
