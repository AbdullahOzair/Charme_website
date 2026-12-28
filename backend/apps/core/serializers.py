import re

from rest_framework import serializers

from .models import ContactMessage


class ContactMessageSerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(source='name', min_length=2, max_length=120)
    email = serializers.EmailField(max_length=254)
    inquiry_type = serializers.ChoiceField(choices=ContactMessage.InquiryType.choices)
    subject = serializers.CharField(max_length=200, default='', allow_blank=True)
    phone = serializers.CharField(max_length=32, default='', allow_blank=True)
    order_number = serializers.CharField(max_length=100, default='', allow_blank=True)
    message = serializers.CharField(min_length=10, max_length=3000)

    class Meta:
        model = ContactMessage
        fields = ['full_name', 'email', 'phone', 'inquiry_type', 'order_number', 'subject', 'message']

    def to_internal_value(self, data):
        if not isinstance(data, dict):
            raise serializers.ValidationError({'non_field_errors': ['Expected a JSON object.']})
        # The existing Charm Club form and older storefronts use name and subject.
        if 'name' in data and 'full_name' not in data:
            data = data.copy()
            data['full_name'] = data.pop('name')
            if data.get('subject'):
                data.setdefault('inquiry_type', ContactMessage.InquiryType.GENERAL)
        if data.keys() - self.fields.keys():
            raise serializers.ValidationError({'non_field_errors': ['Unexpected fields.']})
        errors = {}
        for key, value in data.items():
            if not isinstance(value, str):
                errors[key] = ['Enter text.']
            elif key != 'message' and not value.isprintable() and value:
                errors[key] = ['Use a single line of text.']
            elif key == 'message' and any(not char.isprintable() and char not in '\r\n\t' for char in value):
                errors[key] = ['Remove invalid characters.']
        if errors:
            raise serializers.ValidationError(errors)
        return super().to_internal_value(data)

    def validate_email(self, value):
        return value.lower()

    def validate_phone(self, value):
        if value and (not re.fullmatch(r'\+?[0-9 ()-]+', value)
                      or not 7 <= len(re.sub(r'[^0-9]', '', value)) <= 15):
            raise serializers.ValidationError('Enter a phone number with 7 to 15 digits.')
        return value
