"""
URL configuration for Cart and Orders.
"""

from django.urls import path
from .views import (
    CartView, CartItemView, AddCustomDesignToCartView,
    OrderListCreateView, OrderDetailView, CheckoutRecoveryView, OrderImageView,
    CartSummaryView, ApplyCouponView, CartPreviewView, OrderDesignView
)

urlpatterns = [
    # Cart
    path('cart/', CartView.as_view(), name='cart'),
    path('cart/items/<int:pk>/', CartItemView.as_view(), name='cart-item'),
    path('cart/previews/<int:pk>/', CartPreviewView.as_view(), name='cart-preview'),
    path('cart/custom/', AddCustomDesignToCartView.as_view(), name='cart-custom-design'),
    path('cart/summary/', CartSummaryView.as_view(), name='cart-summary'),
    path('cart/apply-coupon/', ApplyCouponView.as_view(), name='apply-coupon'),
    
    # Orders
    path('orders/', OrderListCreateView.as_view(), name='order-list'),
    path('orders/checkout/<uuid:checkout_key>/', CheckoutRecoveryView.as_view(), name='checkout-recovery'),
    path('orders/images/<int:pk>/', OrderImageView.as_view(), name='order-image'),
    path('orders/items/<int:pk>/design/', OrderDesignView.as_view(), name='order-design'),
    path('orders/items/<int:pk>/media/<int:index>/', OrderDesignView.as_view(), name='order-design-media'),
    path('orders/<str:order_number>/', OrderDetailView.as_view(), name='order-detail'),
]

