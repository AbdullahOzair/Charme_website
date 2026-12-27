"""Public-only storefront reads. The regular staff, cart and order APIs stay private."""
import hashlib
import json
import uuid
from functools import wraps

from django.core.cache import caches
from django.db import transaction
from django.db.models import Q
from django.db.models.signals import post_delete, post_save
from django.http import HttpResponse, JsonResponse
from django.views.decorators.gzip import gzip_page
from django.views.decorators.http import require_GET
from rest_framework.renderers import JSONRenderer

from apps.accessories.models import Bead, Chain, Charm, CharmVariant, ColorPalette, Material
from apps.accessories.serializers import (
    BeadSerializer, ChainSerializer, CharmSerializer, ColorPaletteSerializer, MaterialSerializer,
)
from apps.customization.models import JewelryCategory
from apps.customization.serializers import JewelryCategorySerializer
from .filters import ProductFilter
from .models import Category, Product, ProductImage
from .serializers import CategorySerializer, ProductDetailSerializer, ProductListSerializer

PAGE_SIZE = 12
CACHE_SECONDS = 60


def catalog_cache():
    return caches['catalog']


def invalidate_catalog():
    transaction.on_commit(lambda: catalog_cache().set('revision', uuid.uuid4().hex, None))


def catalog_changed(**kwargs):
    invalidate_catalog()


for model in (Product, ProductImage, Category, JewelryCategory, Bead, Chain, Charm,
              CharmVariant, Material, ColorPalette):
    post_save.connect(catalog_changed, sender=model, dispatch_uid='catalog-save')
    post_delete.connect(catalog_changed, sender=model, dispatch_uid='catalog-delete')


@require_GET
def health(request):
    return JsonResponse({'status': 'ok'})


def public_catalog(view):
    @require_GET
    @gzip_page
    @wraps(view)
    def read(request, **kwargs):
        # Generate absolute media URLs only for the validated host and scheme.
        key = hashlib.sha256(json.dumps([
            catalog_cache().get_or_set('revision', lambda: uuid.uuid4().hex, None),
            request.build_absolute_uri(), view.__name__,
        ]).encode()).hexdigest()
        data = catalog_cache().get(key)
        if data is None:
            result = view(request, **kwargs)
            if isinstance(result, HttpResponse):
                return result
            data = JSONRenderer().render(result)
            catalog_cache().set(key, data, CACHE_SECONDS)
        response = HttpResponse(data, content_type='application/json')
        response['Cache-Control'] = 'public, max-age=30, s-maxage=60, stale-while-revalidate=120'
        response['ETag'] = '"' + hashlib.sha256(data).hexdigest() + '"'
        return response
    return read


def active_products():
    return Product.objects.filter(is_active=True).filter(
        Q(category__isnull=True) | Q(category__is_active=True)
    ).select_related('category')


@public_catalog
def products(request):
    params = request.GET
    ordering = params.get('ordering', '-created_at')
    page = params.get('page', '1')
    search = params.get('search', '').strip()
    if (ordering.lstrip('-') not in ('name', 'price', 'created_at', 'stock')
            or ordering.startswith('--') or not page.isascii() or not page.isdigit()
            or len(page) > 5 or not int(page) or len(search) > 100):
        return JsonResponse({'error': 'Invalid catalog filters.'}, status=400)
    filters = ProductFilter(params, queryset=active_products())
    if not filters.is_valid():
        return JsonResponse({'error': 'Invalid catalog filters.'}, status=400)
    qs = filters.qs.order_by(ordering, 'pk')
    if search:
        qs = qs.filter(Q(name__icontains=search) | Q(description__icontains=search))
    offset = (int(page) - 1) * PAGE_SIZE
    items = list(qs[offset:offset + PAGE_SIZE])
    return {
        'results': ProductListSerializer(items, many=True, context={'request': request}).data,
        'count': qs.count(), 'page': int(page),
        'categories': CategorySerializer(Category.objects.filter(is_active=True), many=True).data,
    }


@public_catalog
def product(request, slug):
    item = active_products().prefetch_related('images').filter(slug=slug).first()
    if item is None:
        return JsonResponse({'error': 'Product unavailable.'}, status=404)
    return ProductDetailSerializer(item, context={'request': request}).data


@public_catalog
def assets(request):
    context = {'request': request}
    return {
        'categories': JewelryCategorySerializer(JewelryCategory.objects.filter(is_active=True), many=True, context=context).data,
        'beads': BeadSerializer(Bead.objects.filter(is_active=True).select_related('material', 'color'), many=True, context=context).data,
        'chains': ChainSerializer(Chain.objects.filter(is_active=True).select_related('material', 'color'), many=True, context=context).data,
        'charms': CharmSerializer(Charm.objects.filter(is_active=True).select_related('material', 'color').prefetch_related('variants'), many=True, context=context).data,
        'materials': MaterialSerializer(Material.objects.filter(is_active=True), many=True).data,
        'colors': ColorPaletteSerializer(ColorPalette.objects.filter(is_active=True), many=True).data,
    }


class PrivateApiResponses:
    """Only the isolated public views can opt out of the API's no-store default."""
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.path.startswith('/api/'):
            public = (request.path.startswith('/api/v1/catalog/') and request.method == 'GET'
                      and response.status_code == 200 and response.get('Cache-Control', '').startswith('public,'))
            if not public:
                response['Cache-Control'] = 'private, no-store'
        return response
