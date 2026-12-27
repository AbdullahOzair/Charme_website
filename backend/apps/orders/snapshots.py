"""Versioned bracelet data shared by the cart, checkout and read-only viewer."""
from decimal import Decimal

from .media import archive

VERSION = 2


def option(record):
    return {'id': record.pk, 'name': record.name} if record else None


def visual(record, kind):
    data = {**option(record), 'color': option(record.color), 'material': option(record.material)}
    if record.color:
        data['color']['hex_code'] = record.color.hex_code
    if kind == 'bead':
        data.update(size_mm=str(record.size_mm), shape=record.shape, transparency=record.transparency,
                    bead_material_type=record.bead_material_type, is_multi_shade=record.is_multi_shade,
                    use_real_photo=record.use_real_photo, shade_colors=record.shade_colors,
                    texture_style=record.texture_style)
    elif kind == 'chain':
        data['thickness_mm'] = str(record.thickness_mm)
    else:
        data.update(size_mm=str(record.size_mm), anchor_x=record.anchor_x, anchor_y=record.anchor_y,
                    charm_type=record.charm_type, jump_ring_color=record.jump_ring_color)
    return data


def freeze(snapshot, records, variants):
    """Archive each distinct asset once per design, before entering a checkout transaction."""
    files = {}

    def copy(field, model=False):
        if not field:
            return None
        if field.name not in files:
            files[field.name] = archive(field, model=model)
        if not files[field.name]:
            snapshot['complete'] = False
        return files[field.name] or None

    snapshot.update(version=VERSION, complete=True, layout='bracelet-scene-v1')
    for part in snapshot['components']:
        kind = part['kind']
        if kind not in records:
            continue
        row = records[kind][part['id']]
        data = part['visual']
        data['model_file'] = copy(row.model_file, model=True)
        data['thumbnail'] = copy(row.thumbnail or row.image)
        if kind == 'bead' and (row.use_real_photo or row.is_multi_shade):
            data['texture'] = copy(row.texture or row.image)
        if kind == 'charm':
            data['image'] = copy(row.image or row.preview_image or row.thumbnail)
    for placed in snapshot['config']['selectedCharms']:
        if placed['variantId']:
            variant = variants[placed['variantId']]
            placed['image'] = copy(variant.image or variant.charm.image)
    return snapshot


def finalize(snapshot, quantity, price, preview):
    components = []
    for part in snapshot['components']:
        count = part.get('quantity', 1)
        components.append({**part, 'quantity': count, 'required': count * quantity,
                           'subtotal': str(Decimal(part['price']) * count),
                           'total': str(Decimal(part['price']) * count * quantity)})
    return {'version': VERSION, 'complete': False, 'layout': 'bracelet-scene-v1',
            **snapshot, 'components': components, 'quantity': quantity,
            'bead_count': len(snapshot['config']['selectedBeads']), 'unit_price': str(price),
            'subtotal': str(price * quantity), 'preview': preview}
