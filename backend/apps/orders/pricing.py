"""The catalog is the price source for both the displayed quote and the order."""
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
import json
import math

from rest_framework.exceptions import ValidationError

from apps.accessories.models import Bead, Chain, Charm, CharmVariant, ColorPalette, Material
from apps.cart.models import Coupon
from apps.core.models import StoreSettings
from apps.customization.models import JewelryCategory
from apps.products.models import Product
from .models import Order
from .snapshots import visual, freeze, finalize

STOCK = {'product': Product, 'bead': Bead, 'chain': Chain, 'charm': Charm}
ZERO = Decimal('0.00')
MAX_AMOUNT = Decimal('99999999.99')


def money(value):
    return value.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def invalid_design():
    raise ValidationError('Check your bracelet selections and save the design again.')


def selection_id(value):
    if type(value) is not int or not 0 < value <= 2147483647:
        invalid_design()
    return value


def selections(config):
    if not isinstance(config, dict):
        invalid_design()
    beads = config.get('selectedBeads', config.get('bead_ids', []))
    charms = config.get('selectedCharms', config.get('charm_ids', []))
    chain = config.get('selectedChain', config.get('chain_id'))
    length = config.get('braceletLength')
    if length is not None and (type(length) not in (float, int) or not 14 <= length <= 22 or length * 2 % 1):
        invalid_design()
    if not isinstance(beads, list) or len(beads) > math.floor((length or 18) + 2.5):
        invalid_design()
    if not isinstance(charms, list) or len(charms) > 8 or not (beads or charms or chain):
        invalid_design()
    ring = config.get('charmRingColor', 'gold')
    if ring not in ('gold', 'silver'):
        invalid_design()
    result = {
        'braceletLength': length, 'charmRingColor': ring,
        'selectedBeads': [selection_id(b.get('id') if isinstance(b, dict) else b) for b in beads],
        'selectedCharms': [],
    }
    for field, legacy in [('selectedChain', 'chain_id'), ('selectedMaterial', 'material_id'),
                          ('selectedColor', 'color_id'), ('category', 'category')]:
        value = config.get(field, config.get(legacy))
        result[field] = selection_id(value) if value is not None else None
    for charm in charms:
        entry = charm if isinstance(charm, dict) else {'id': charm}
        angle = entry.get('angle', 0)
        if type(angle) not in (int, float) or not -100000 <= angle <= 100000:
            invalid_design()
        variant = entry.get('variantId')
        result['selectedCharms'].append({
            'id': selection_id(entry.get('id')), 'angle': angle,
            'variantId': selection_id(variant) if variant is not None else None,
        })
    return result


def catalog(model, ids, lock):
    if not ids:
        return {}
    rows = model.objects.filter(pk__in=ids, is_active=True).order_by('pk')
    if model in (Bead, Chain, Charm):
        rows = rows.select_related('color', 'material')
    if lock:
        rows = rows.select_for_update(of=('self',))
    records = {row.pk: row for row in rows}
    if len(records) != len(set(ids)):
        raise ValidationError('An item is no longer available. Please review your cart or bracelet.')
    return records


def price_design(config, lock=False, capture=False):
    config = selections(config)
    counts = {
        'bead': Counter(config['selectedBeads']),
        'chain': Counter([config['selectedChain']] if config['selectedChain'] else []),
        'charm': Counter(c['id'] for c in config['selectedCharms']),
    }
    total = ZERO
    components = []
    inventory = {}
    assets = {}
    for kind, quantities in counts.items():
        records = catalog(STOCK[kind], quantities, lock)
        assets[kind] = records
        for pk, count in quantities.items():
            record = records[pk]
            if record.stock < count or record.price < 0:
                raise ValidationError(f'Not enough {record.name} available. Please choose another item.')
            total += record.price * count
            inventory[f'{kind}:{pk}'] = count
            components.append({'kind': kind, 'id': pk, 'name': record.name,
                               'quantity': count, 'price': str(record.price), 'visual': visual(record, kind)})
    for field, model in [('selectedMaterial', Material), ('selectedColor', ColorPalette),
                         ('category', JewelryCategory)]:
        pk = config[field]
        if pk:
            option = catalog(model, [pk], lock)[pk]
            adjustment = option.price_modifier if model is Material else ZERO
            total += adjustment
            part = {'kind': field, 'id': pk, 'name': option.name, 'price': str(adjustment)}
            if model is ColorPalette:
                part['hex_code'] = option.hex_code
            components.append(part)
    variants = {c['variantId'] for c in config['selectedCharms'] if c['variantId']}
    by_id = {}
    if variants:
        options = CharmVariant.objects.filter(pk__in=variants).select_related('charm')
        if lock:
            options = options.select_for_update()
        by_id = {v.pk: v for v in options}
        for charm in config['selectedCharms']:
            if charm['variantId']:
                variant = by_id.get(charm['variantId'])
                if not variant or variant.charm_id != charm['id']:
                    invalid_design()
                charm['variantColor'] = variant.color_name
                charm['variantHex'] = variant.color_hex
    if total < ZERO or total > MAX_AMOUNT:
        invalid_design()
    snapshot = {'config': config, 'components': components}
    if capture:
        freeze(snapshot, assets, by_id)
    return total, snapshot, inventory


@dataclass
class Line:
    item: object
    unit_price: Decimal
    customization: dict
    inventory: dict

    @property
    def subtotal(self):
        return self.unit_price * self.item.quantity


def price_lines(cart, lock=False):
    items = cart.items.select_related('product', 'custom_design').order_by('pk')
    if lock:
        items = items.select_for_update(of=('self',))
    items = list(items)
    products = catalog(Product, [item.product_id for item in items if item.product_id], lock)
    lines = []
    stock = Counter()
    for item in items:
        if not 1 <= item.quantity <= 100 or bool(item.product_id) == bool(item.custom_design_id):
            raise ValidationError('Please review the quantities in your cart.')
        if item.product_id:
            item.product = products[item.product_id]
            price = item.product.final_price
            snapshot = {}
            inventory = {f'product:{item.product_id}': 1}
        else:
            design = item.custom_design
            if design.user_id != cart.user_id:
                invalid_design()
            frozen = item.snapshot or design.snapshot
            price, current, inventory = price_design(frozen.get('config', design.config_json), lock)
            if frozen:
                # Only the prices and availability are live. Preserve the original names and visuals.
                prices = {(part['kind'], part['id']): part['price'] for part in current['components']}
                snapshot = {**frozen, 'components': [
                    {**part, 'price': prices[part['kind'], part['id']]} for part in frozen['components']
                ]}
            else:
                snapshot = current
            snapshot.update({'design_id': design.pk, 'name': frozen.get('name', design.name)})
            snapshot = finalize(snapshot, item.quantity, price, frozen.get('preview', design.preview_key))
            item.custom_snapshot = snapshot
            design.total_price = price
        if price < ZERO:
            raise ValidationError('This item has an invalid price. Please contact the store.')
        quantities = {key: count * item.quantity for key, count in inventory.items()}
        stock.update(quantities)
        lines.append(Line(item, price, snapshot, quantities))
    validate_inventory(stock, lock)
    return lines


def validate_inventory(stock, lock):
    for kind, model in STOCK.items():
        requested = {int(key.split(':')[1]): count for key, count in stock.items()
                     if key.startswith(kind + ':')}
        records = catalog(model, requested, lock)
        for pk, quantity in requested.items():
            if records[pk].stock < quantity:
                raise ValidationError(f'Only {records[pk].stock} of {records[pk].name} available. Please update your cart.')


def eligible_coupon(code, user_id, subtotal, lock):
    if not code:
        return None
    query = Coupon.objects.filter(code__iexact=code)
    if lock:
        query = query.select_for_update()
    coupon = query.first()
    if (not coupon or not coupon.is_valid or coupon.discount_value < 0
            or (coupon.usage_limit is not None and coupon.times_used >= coupon.usage_limit)):
        raise ValidationError('This coupon is invalid, expired or fully used. Please remove it.')
    if subtotal < coupon.minimum_order_amount:
        raise ValidationError(f'This coupon requires an order of at least Rs. {coupon.minimum_order_amount}.')
    if user_id and Order.objects.filter(
        user_id=user_id, coupon=coupon, released_at__isnull=True
    ).count() >= coupon.usage_limit_per_user:
        raise ValidationError('You have already used this coupon.')
    return coupon


def quote(cart, code='', lock=False):
    from apps.cart.serializers import CouponSerializer
    from .serializers import CartItemSerializer
    lines = price_lines(cart, lock)
    subtotal = sum((line.subtotal for line in lines), ZERO)
    coupon = eligible_coupon(code, cart.user_id, subtotal, lock)
    settings = StoreSettings.get_settings()
    shipping = ZERO if not lines or subtotal >= settings.free_shipping_threshold else settings.shipping_cost
    discount = ZERO
    if coupon:
        discount = money(min(subtotal, coupon.calculate_discount(subtotal)))
        if coupon.discount_type == Coupon.DiscountType.FREE_SHIPPING:
            shipping = ZERO
    total = subtotal - discount + shipping
    if subtotal > MAX_AMOUNT or total > MAX_AMOUNT or total < ZERO or shipping < ZERO:
        raise ValidationError('Please review your order total.')
    summary = {
        'subtotal': str(subtotal), 'shipping_cost': str(shipping), 'discount': str(discount),
        'total': str(total), 'free_shipping_threshold': str(settings.free_shipping_threshold),
        'coupon': CouponSerializer(coupon).data if coupon else None,
        'item_count': len(lines),
        'items': CartItemSerializer([line.item for line in lines], many=True, context={'summary': True}).data,
    }
    summary['quote_id'] = digest([cart.pk, summary, [line.customization for line in lines]])
    return lines, coupon, summary
