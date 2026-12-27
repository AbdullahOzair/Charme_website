"""Read-only recovery for pre-snapshot orders. Never consult the mutable catalog."""
from decimal import Decimal, InvalidOperation

from django.http import FileResponse, Http404
from rest_framework.exceptions import ValidationError

from apps.customization.models import CustomDesign
from .pricing import selections
from .media import MAX_ASSET, preview_bytes


def legacy_id(item):
    data = item.customization
    if item.image_key or not isinstance(data, dict) or 'version' in data:
        return None
    pk = data.get('design_id')
    return pk if type(pk) is int and 0 < pk <= 2147483647 else None


def original_design(item, designs=None):
    pk = legacy_id(item)
    if not pk:
        return None
    if designs is None:
        designs = CustomDesign.objects.filter(
            user_id=item.order.user_id, status=CustomDesign.STATUS_ORDERED,
        ).in_bulk([pk])
    design = designs.get(pk)
    if (not design or not design.preview_image or design.user_id != item.order.user_id
            or design.status != CustomDesign.STATUS_ORDERED or design.name != item.product_name
            or design.updated_at > item.order.created_at):
        return None
    try:
        if selections(design.config_json) == selections(item.customization.get('config')):
            return design
    except ValidationError:
        pass
    return None


def legacy_preview(item):
    design = original_design(item)
    if not design:
        raise Http404
    try:
        with design.preview_image.open('rb') as image:
            data = image.read(MAX_ASSET + 1)
        if len(data) > MAX_ASSET:
            raise Http404
        source, content_type = preview_bytes(data)
    except (OSError, ValidationError):
        raise Http404
    response = FileResponse(source, content_type=content_type)
    response['Cache-Control'] = 'private, no-store'
    response['X-Content-Type-Options'] = 'nosniff'
    return response


def historical_parts(item):
    data = item.customization
    if not isinstance(data, dict) or not isinstance(data.get('components'), list):
        return []
    parts = []
    for original in data['components']:
        if not isinstance(original, dict):
            continue
        part = original.copy()
        count = part.get('quantity')
        if count is None and part.get('kind') in ('selectedMaterial', 'selectedColor', 'category'):
            count = 1
        if type(count) is int and 0 < count <= 100 and 'version' not in data:
            part['quantity'] = count
            try:
                price = Decimal(str(part.get('price')))
                if price.is_finite() and abs(price) <= 99999999:
                    part['subtotal'] = str(price * count)
                    part['total'] = str(price * count * item.quantity)
            except InvalidOperation:
                pass
        if 'version' not in data and isinstance(item.inventory, dict):
            key = f"{part.get('kind')}:{part.get('id')}"
            if key in item.inventory:
                part['required'] = item.inventory[key]
        parts.append(part)
    return parts
