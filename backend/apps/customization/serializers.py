# backend/apps/customization/serializers.py
import base64
import binascii

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from rest_framework import serializers

from apps.orders.pricing import price_design
from apps.orders.media import MAX_IMAGE, preview
from .models import JewelryCategory, Bracelet, CustomDesign

User = get_user_model()


class UserMinimalSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ['id', 'email']
        read_only_fields = ['id', 'email']


class JewelryCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = JewelryCategory
        fields = '__all__'
        read_only_fields = ['id', 'slug']


class BraceletSerializer(serializers.ModelSerializer):
    category = JewelryCategorySerializer(read_only=True)

    class Meta:
        model = Bracelet
        fields = '__all__'
        read_only_fields = ['id']


class DesignPricingSerializer(serializers.ModelSerializer):
    preview_image = serializers.FileField(required=False, write_only=True)
    preview_image_base64 = serializers.CharField(write_only=True, required=False, allow_blank=True,
                                                  max_length=MAX_IMAGE * 4 // 3 + 64)

    def validate(self, attrs):
        if self.instance and (self.instance.status == CustomDesign.STATUS_ORDERED or self.instance.cart_items.exists()):
            raise serializers.ValidationError('Save a new copy to change a design in your cart or orders.')
        config = attrs.get('config_json', self.instance.config_json if self.instance else {})
        changed = not self.instance or self.instance.config_json != config
        raw = attrs.pop('preview_image_base64', '')
        image = attrs.pop('preview_image', None)
        if raw:
            if image:
                raise serializers.ValidationError('Provide a single preview.')
            try:
                image = ContentFile(base64.b64decode(raw.split(',')[-1], validate=True))
            except (binascii.Error, ValueError):
                raise serializers.ValidationError('Invalid preview image.')
        if image and getattr(image, 'content_type', None) not in (None, 'image/webp', 'image/jpeg', 'image/png'):
            raise serializers.ValidationError('Upload a valid PNG, JPEG or WebP preview.')
        if changed or image:
            attrs['preview_key'] = preview(image)
            attrs['preview_image'] = None
        attrs['total_price'], snapshot, _ = price_design(config, capture=changed)
        if changed:
            attrs['snapshot'] = snapshot
            attrs['config_json'] = {**snapshot['config'], 'selectedCharms': [
                {k: charm[k] for k in ('id', 'angle', 'variantId')} for charm in snapshot['config']['selectedCharms']
            ]}
        return attrs

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data['preview_image'] = preview_url(instance, self.context.get('request'))
        return data


def preview_url(design, request=None):
    if design.preview_key:
        return f'/customization/previews/{design.pk}/'
    if design.preview_image:
        return request.build_absolute_uri(design.preview_image.url) if request else design.preview_image.url
    return None


class CustomDesignSerializer(DesignPricingSerializer):
    user = UserMinimalSerializer(read_only=True)

    class Meta:
        model = CustomDesign
        fields = ['id', 'user', 'name', 'config_json', 'preview_image', 'preview_image_base64',
                  'total_price', 'status', 'created_at', 'updated_at']
        read_only_fields = ['id', 'user', 'created_at', 'updated_at', 'status', 'total_price']


class SaveDesignSerializer(DesignPricingSerializer):
    class Meta:
        model = CustomDesign
        fields = ['name', 'config_json', 'total_price', 'preview_image', 'preview_image_base64']
        read_only_fields = ['total_price']
