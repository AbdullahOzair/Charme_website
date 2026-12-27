"""
Views for Cart and Order APIs.
"""

from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.views import APIView
from rest_framework.authentication import SessionAuthentication
from rest_framework_simplejwt.authentication import JWTAuthentication
from django.db import transaction
from rest_framework.exceptions import ValidationError
from .pricing import price_lines, quote
from .checkout import place_order, CheckoutConflict

from .models import Cart, CartItem, Order
from .serializers import (
    CartSerializer, AddToCartSerializer, UpdateCartItemSerializer,
    OrderSerializer, CreateOrderSerializer, AddCustomDesignToCartSerializer
)
from apps.products.models import Product



def _guest_key(request):
    """
    Stable id for a guest's cart. Prefer the client-supplied X-Guest-Cart header
    (cookie-free, works cross-domain); fall back to the Django session key.
    """
    key = request.headers.get('X-Guest-Cart') or request.session.session_key
    if key and len(key) > 255:
        raise ValidationError('Invalid cart identifier.')
    return key


@transaction.atomic
def get_cart(request, user=None):
    """Get or create cart for user/guest, merging a guest cart into the user cart on login."""
    guest_key = _guest_key(request)

    user = user or request.user
    if user.is_authenticated:
        user_cart, _ = Cart.objects.select_for_update().get_or_create(user=user)

        # Merge a guest cart (by header or session) into the user's cart on login.
        if guest_key:
            guest_cart = Cart.objects.select_for_update().filter(session_id=guest_key, user__isnull=True).first()
            if guest_cart:
                for guest_item in guest_cart.items.all():
                    if guest_item.product_id is None:
                        continue  # custom designs never live in a guest cart
                    user_item, created = CartItem.objects.get_or_create(
                        cart=user_cart,
                        product=guest_item.product,
                        defaults={'quantity': guest_item.quantity},
                    )
                    if not created:
                        user_item.quantity += guest_item.quantity
                        user_item.save()
                guest_cart.delete()

        return user_cart

    # Guest: key off the header; only touch the session if no header was sent.
    if not guest_key:
        request.session.create()
        guest_key = request.session.session_key
    cart, _ = Cart.objects.get_or_create(session_id=guest_key, user__isnull=True)
    return cart


# =============================================================================
# CSRF-Exempt Session Authentication for Cart (allows guest users)
# =============================================================================

class CsrfExemptSessionAuthentication(SessionAuthentication):
    """Session auth without CSRF enforcement for cart API."""
    def enforce_csrf(self, request):
        return  # Skip CSRF check


# =============================================================================
# CART VIEWS
# =============================================================================

class CartView(APIView):
    """
    GET  /api/v1/cart/     - Get cart
    POST /api/v1/cart/     - Add to cart
    DELETE /api/v1/cart/   - Clear cart
    """
    authentication_classes = [JWTAuthentication, CsrfExemptSessionAuthentication]
    permission_classes = [AllowAny]
    
    def get(self, request):
        """Get current cart."""
        cart = get_cart(request)
        serializer = CartSerializer(cart, context={'request': request})
        return Response(serializer.data)
    
    @transaction.atomic
    def post(self, request):
        """Add product to cart."""
        serializer = AddToCartSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        cart = get_cart(request)
        product = Product.objects.filter(id=serializer.validated_data['product_id'], is_active=True).first()
        if not product:
            raise ValidationError('This product is unavailable.')
        quantity = serializer.validated_data['quantity']
        
        # Check stock
        if product.stock < quantity:
            return Response(
                {'error': f'Only {product.stock} items available'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Add or update cart item
        cart_item, created = CartItem.objects.get_or_create(
            cart=cart,
            product=product,
            defaults={'quantity': quantity}
        )
        
        if not created:
            cart_item.quantity += quantity
            if cart_item.quantity > product.stock:
                return Response(
                    {'error': f'Only {product.stock} items available'},
                    status=status.HTTP_400_BAD_REQUEST
                )
            cart_item.save()
        price_lines(cart)
        
        return Response(CartSerializer(cart, context={'request': request}).data, status=status.HTTP_201_CREATED)
    
    @transaction.atomic
    def delete(self, request):
        """Clear cart."""
        cart = get_cart(request)
        cart.items.all().delete()
        return Response({'message': 'Cart cleared'})


class CartItemView(APIView):
    """
    PATCH  /api/v1/cart/items/{id}/  - Update quantity
    DELETE /api/v1/cart/items/{id}/  - Remove item
    """
    authentication_classes = [JWTAuthentication, CsrfExemptSessionAuthentication]
    permission_classes = [AllowAny]
    
    @transaction.atomic
    def patch(self, request, pk):
        """Update cart item quantity."""
        cart = get_cart(request)
        
        try:
            item = cart.items.get(pk=pk)
        except CartItem.DoesNotExist:
            return Response({'error': 'Item not found'}, status=status.HTTP_404_NOT_FOUND)
        
        serializer = UpdateCartItemSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        quantity = serializer.validated_data['quantity']
        
        if item.product_id and quantity > item.product.stock:
            return Response(
                {'error': f'Only {item.product.stock} items available'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        item.quantity = quantity
        item.save()
        price_lines(cart)
        return Response(CartSerializer(cart, context={"request": request}).data)
    
    @transaction.atomic
    def delete(self, request, pk):
        """Remove item from cart."""
        cart = get_cart(request)

        try:
            item = cart.items.get(pk=pk)
            item.delete()
        except CartItem.DoesNotExist:
            return Response({'error': 'Item not found'}, status=status.HTTP_404_NOT_FOUND)

        return Response(CartSerializer(cart, context={"request": request}).data)


class AddCustomDesignToCartView(APIView):
    """
    POST /api/v1/cart/custom/  - Add a saved custom design to the cart.
    """
    authentication_classes = [JWTAuthentication, CsrfExemptSessionAuthentication]
    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def post(self, request):
        from apps.customization.models import CustomDesign

        serializer = AddCustomDesignToCartSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        design_id = serializer.validated_data['custom_design_id']
        quantity = serializer.validated_data['quantity']

        try:
            design = CustomDesign.objects.get(id=design_id, user=request.user)
        except CustomDesign.DoesNotExist:
            return Response(
                {'error': 'Custom design not found or does not belong to you'},
                status=status.HTTP_404_NOT_FOUND,
            )

        cart = get_cart(request)
        if design.status == CustomDesign.STATUS_ORDERED:
            raise ValidationError('Save a new copy of this design before ordering again.')
        _, created = CartItem.objects.get_or_create(
            cart=cart,
            custom_design=design,
            defaults={'quantity': quantity},
        )
        price_lines(cart)

        return Response(
            CartSerializer(cart, context={'request': request}).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


# =============================================================================
# ORDER VIEWS
# =============================================================================

class OrderListCreateView(generics.ListCreateAPIView):
    """
    GET  /api/v1/orders/  - List user orders
    POST /api/v1/orders/  - Create order from cart
    """
    permission_classes = [IsAuthenticated]
    
    def get_serializer_class(self):
        if self.request.method == 'POST':
            return CreateOrderSerializer
        return OrderSerializer
    
    def get_queryset(self):
        return Order.objects.filter(user=self.request.user).select_related("payment").prefetch_related("items")
    
    def create(self, request, *args, **kwargs):
        serializer = CreateOrderSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if data['payment_method'] != 'cod' and not Order.objects.filter(
            checkout_key=data['checkout_key'], user=request.user
        ).exists():
            from apps.payments import raast
            enabled = raast.available() if data['payment_method'] == 'raast' else raast.capabilities().get('CYBERSOURCE')
            if not enabled:
                return Response({'error': 'Online payment is unavailable. Please choose Cash on Delivery.'}, status=400)
        try:
            order, created = place_order(request, serializer.validated_data, get_cart)
        except CheckoutConflict as exc:
            return Response(exc.data, status=status.HTTP_409_CONFLICT)
        return Response(OrderSerializer(order).data, status=201 if created else 200)


class OrderDetailView(generics.RetrieveAPIView):
    """
    GET /api/v1/orders/{order_number}/  - Get order details
    """
    permission_classes = [IsAuthenticated]
    serializer_class = OrderSerializer
    lookup_field = 'order_number'
    
    def get_queryset(self):
        return Order.objects.filter(user=self.request.user).select_related("payment").prefetch_related("items")


class CheckoutRecoveryView(OrderDetailView):
    lookup_field = 'checkout_key'


# =============================================================================
# CART SUMMARY & COUPON VIEWS
# =============================================================================

class CartSummaryView(APIView):
    """
    GET /api/v1/cart/summary/?coupon=CODE  - Get cart summary with pricing
    """
    authentication_classes = [JWTAuthentication, CsrfExemptSessionAuthentication]
    permission_classes = [AllowAny]
    
    def get(self, request):
        code = request.query_params.get('coupon', '').strip()
        _, _, summary = quote(get_cart(request), code)
        return Response({'success': True, 'data': summary})


class ApplyCouponView(APIView):
    authentication_classes = [JWTAuthentication, CsrfExemptSessionAuthentication]
    permission_classes = [AllowAny]

    def post(self, request):
        code = request.data.get('code')
        if not isinstance(code, str) or not code.strip() or len(code) > 50:
            raise ValidationError('Enter a valid coupon code.')
        _, _, summary = quote(get_cart(request), code.strip())
        return Response({'success': True, 'data': summary})
