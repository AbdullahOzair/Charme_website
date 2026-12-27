# backend/apps/customization/views.py
from django.shortcuts import get_object_or_404
from apps.orders.media import media_response
from rest_framework import viewsets, filters, status
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import JewelryCategory, Bracelet, CustomDesign
from .serializers import (
    JewelryCategorySerializer,
    BraceletSerializer,
    CustomDesignSerializer,
    SaveDesignSerializer, preview_url,
)
from .cleanup import delete_expired_designs, maybe_global_sweep


class JewelryCategoryViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = JewelryCategory.objects.filter(is_active=True)
    serializer_class = JewelryCategorySerializer
    permission_classes = [AllowAny]
    lookup_field = 'slug'


class BraceletViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Bracelet.objects.filter(is_active=True).select_related('category')
    serializer_class = BraceletSerializer
    permission_classes = [AllowAny]
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ['name']
    ordering_fields = ['name', 'base_price']
    ordering = ['name']


class CustomDesignViewSet(viewsets.ModelViewSet):
    serializer_class = CustomDesignSerializer
    permission_classes = [IsAuthenticated]
    filter_backends = [filters.OrderingFilter]
    ordering_fields = ['created_at', 'updated_at', 'total_price']
    ordering = ['-updated_at']

    def get_queryset(self):
        if self.action == 'list':
            delete_expired_designs(user=self.request.user)
        return CustomDesign.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user, status=CustomDesign.STATUS_SAVED)

    def perform_destroy(self, instance):
        from rest_framework.exceptions import ValidationError
        if instance.cart_items.exists() or instance.status == CustomDesign.STATUS_ORDERED:
            raise ValidationError('This design belongs to a cart or order.')
        instance.delete()


class SaveDesignView(APIView):
    """Save a priced design with an optional validated multipart preview."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = SaveDesignSerializer(
            data=request.data,
            context={'request': request},
        )
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        design = serializer.save(user=request.user, status=CustomDesign.STATUS_SAVED)

        return Response(
            {
                'id': design.id,
                'name': design.name,
                'total_price': str(design.total_price),
                'status': design.status,
                'preview_image_url': preview_url(design, request),
            },
            status=status.HTTP_201_CREATED,
        )


class DesignPreviewView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        design = get_object_or_404(CustomDesign, user=request.user, pk=pk)
        return media_response(design.preview_key)


class SavedDesignsListView(APIView):
    """
    GET /api/v1/customization/saved/
    Returns all CustomDesign records for the authenticated user,
    ordered by created_at descending.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        # Auto-expire: daily global sweep (throttled) + this user's expired designs.
        maybe_global_sweep()
        delete_expired_designs(user=request.user)

        designs = (
            CustomDesign.objects
            .filter(user=request.user)
            .order_by('-created_at')
        )
        serializer = CustomDesignSerializer(
            designs,
            many=True,
            context={'request': request},
        )
        return Response(serializer.data)
