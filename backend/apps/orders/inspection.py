"""Read-only display data derived exclusively from the purchased item."""
from math import floor, tau

from django.urls import reverse

from .snapshots import VERSION
from .legacy import historical_parts, original_design


def inspection(item, *, customer=False):
    data = item.customization if isinstance(item.customization, dict) else {}
    config = data.get('config', data)
    if not isinstance(config, dict):
        config = {}
    parts = historical_parts(item)
    result = {
        'item': item, 'custom': bool(data), 'design_id': data.get('design_id'),
        'length': config.get('braceletLength'), 'ring': config.get('charmRingColor'),
        'parts': parts, 'sequence': [], 'charms': [], 'files': [],
    }

    def url(key):
        if not isinstance(key, str) or not key.startswith('order-media/') or '.' not in key:
            return None
        if key not in result['files']:
            result['files'].append(key)
        index = result['files'].index(key)
        if customer:
            return f'/orders/items/{item.pk}/media/{index}/'
        return reverse('admin:orders_order_media', args=[item.pk, index, key.rsplit('.', 1)[-1]])

    result['image'] = url(item.image_key)
    if not customer and not result['image'] and original_design(item):
        result['image'] = reverse('admin:orders_legacy_preview', args=[item.pk])
        result['saved_preview'] = True
    if not data:
        return result
    assets = {}
    result['parts'] = []
    for part in parts:
        kind, pk = part.get('kind'), part.get('id')
        if type(pk) is not int or not isinstance(kind, str):
            result['parts'].append(part)
            continue
        visual = part.get('visual')
        if not isinstance(visual, dict):
            visual = {'name': part.get('name'), 'id': pk}
        visual = dict(visual)
        for field in ('thumbnail', 'model_file', 'image', 'texture'):
            visual[field] = url(visual.get(field))
        part = {**part, 'visual': visual if kind in ('bead', 'charm', 'chain') else None}
        result['parts'].append(part)
        assets[kind, pk] = visual
        if kind == 'selectedColor':
            result['color'] = {'name': part.get('name'), 'hex_code': part.get('hex_code')}
        if kind == 'selectedMaterial':
            result['material'] = part.get('name')
        if kind == 'category':
            result['category'] = part.get('name')
        if kind == 'chain':
            result['chain'] = visual

    beads = config.get('selectedBeads', config.get('bead_ids'))
    charms = config.get('selectedCharms', config.get('charm_ids', []))
    complete = (data.get('version') == VERSION and data.get('complete')
                and data.get('layout') == 'bracelet-scene-v1')
    if not isinstance(beads, list) or not isinstance(charms, list):
        return result
    for bead in beads:
        pk = bead.get('id') if isinstance(bead, dict) else bead
        if type(pk) is not int:
            return result
        asset = assets.get(('bead', pk))
        if not asset:
            complete = False
        result['sequence'].append(asset or {'id': pk})
    for position, charm in enumerate(charms):
        placed = charm if isinstance(charm, dict) else {'id': charm}
        pk = placed.get('id')
        if type(pk) is not int:
            return result
        asset = assets.get(('charm', pk))
        if not asset or type(placed.get('angle')) not in (int, float):
            complete = False
        selected = {**(asset or {'id': pk}), **placed, 'instanceId': position}
        if placed.get('image'):
            selected['image'] = url(placed['image'])
        if beads and type(placed.get('angle')) in (int, float):
            # Same nearest-gap rule as BraceletScene, with a one-based label for assembly.
            gap = floor(placed['angle'] / tau * len(beads)) % len(beads)
            selected['after'] = gap + 1
            selected['before'] = (gap + 1) % len(beads) + 1
        result['charms'].append(selected)
    if complete and (result['sequence'] or result['charms'] or result.get('chain')):
        if customer:
            # Only send the fields consumed by the jewelry scene, never arbitrary snapshot keys.
            visible = ('id', 'name', 'color', 'material', 'size_mm', 'shape', 'transparency',
                       'bead_material_type', 'is_multi_shade', 'use_real_photo', 'shade_colors',
                       'texture_style', 'thickness_mm', 'anchor_x', 'anchor_y', 'charm_type',
                       'jump_ring_color', 'model_file', 'thumbnail', 'texture', 'image',
                       'instanceId', 'angle', 'variantId', 'variantColor', 'variantHex')
            def public_asset(asset):
                return {key: asset[key] for key in visible if key in asset}

            result['sequence'] = [public_asset(bead) for bead in result['sequence']]
            result['charms'] = [public_asset(charm) for charm in result['charms']]
            if result.get('chain'):
                result['chain'] = public_asset(result['chain'])
        result['viewer'] = {
            'selectedBeads': result['sequence'], 'selectedChain': result.get('chain'),
            'selectedCharms': result['charms'], 'selectedColor': result.get('color'),
            'charmRingColor': result['ring'],
        }
    return result
