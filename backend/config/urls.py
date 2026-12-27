"""
URL configuration for Charmé project.
"""

from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from rest_framework_simplejwt.views import TokenRefreshView

from apps.products import catalog

urlpatterns = [
    path('health/', catalog.health, name='health'),
    path('api/v1/catalog/', catalog.products, name='catalog'),
    path('api/v1/catalog/assets/', catalog.assets, name='catalog-assets'),
    path('api/v1/catalog/products/<slug:slug>/', catalog.product, name='catalog-product'),
    path('admin/', admin.site.urls),

    # API Routes
    path('api/v1/auth/', include('apps.accounts.urls')),
    path('api/v1/products/', include('apps.products.urls')),
    path('api/v1/', include('apps.orders.urls')),          # Cart & Orders
    path('api/v1/payments/', include('apps.payments.urls')),
    path('api/v1/', include('apps.core.urls')),             # Contact, etc.
    path('api/v1/customization/', include('apps.customization.urls')),
    path('api/v1/accessories/', include('apps.accessories.urls')),
    path('api/v1/configurator/', include('apps.configurator.urls')),

    # JWT Token Refresh
    path('api/v1/auth/token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),
]

# Serve media files in development
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
