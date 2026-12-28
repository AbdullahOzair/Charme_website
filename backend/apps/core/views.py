import io
import uuid
from datetime import timedelta

from django.conf import settings
from django.db import DatabaseError, transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac
from rest_framework.exceptions import ParseError, Throttled
from rest_framework.parsers import JSONParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import ContactMessage, ContactRateLimit
from .notifications import notify_inquiry
from .serializers import ContactMessageSerializer


class ContactJSONParser(JSONParser):
    def parse(self, stream, media_type=None, parser_context=None):
        limit = 16 * 1024
        raw = stream.read(limit + 1)
        if len(raw) > limit:
            raise ParseError('Your submission is too large.')
        try:
            return super().parse(io.BytesIO(raw), media_type, parser_context)
        except RecursionError:
            raise ParseError('Invalid JSON.')


def locked_counter(scope, identifier, duration):
    """Serialize updates across workers using the shared database."""
    key = salted_hmac('contact.' + scope, identifier, algorithm='sha256').hexdigest()
    now = timezone.now()
    counter, created = ContactRateLimit.objects.select_for_update().get_or_create(
        key=key, defaults={'expires_at': now + duration},
    )
    if not created and counter.expires_at <= now:
        counter.count = 0
        counter.expires_at = now + duration
    return counter


def consume(counter, limit):
    if counter.count >= limit:
        raise Throttled(wait=max(1, (counter.expires_at - timezone.now()).total_seconds()))
    counter.count += 1
    counter.save(update_fields=['count', 'expires_at'])


def store_inquiry(serializer):
    with transaction.atomic():
        fields = serializer.validated_data
        counter = locked_counter('email', fields['email'], timedelta(hours=1))
        # The same email lock protects the duplicate check and insertion.
        previous = ContactMessage.objects.filter(
            created_at__gte=timezone.now() - timedelta(minutes=10),
            reference__isnull=False, **fields,
        ).first()
        if previous:
            return previous, False
        consume(counter, 5)
        inquiry = serializer.save(
            reference=uuid.uuid4(), email_notification_status=ContactMessage.Notification.PENDING,
        )
        transaction.on_commit(lambda: notify_inquiry(inquiry))
        return inquiry, True


class ContactMessageView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = []
    parser_classes = [ContactJSONParser]

    def post(self, request):
        origin = request.headers.get('Origin')
        if origin and origin not in settings.CORS_ALLOWED_ORIGINS:
            return Response({'success': False}, status=403)

        try:
            # Use the direct peer only. A shared reverse proxy may serve many customers.
            peer = request.META.get('REMOTE_ADDR', 'unknown')
            with transaction.atomic():
                counter = locked_counter('peer', peer, timedelta(minutes=1))
                consume(counter, 120)
            if counter.count == 1:
                ContactRateLimit.objects.filter(expires_at__lte=timezone.now()).delete()

            serializer = ContactMessageSerializer(data=request.data)
            if not serializer.is_valid():
                return Response({'success': False, 'errors': serializer.errors}, status=400)
            inquiry, created = store_inquiry(serializer)
        except DatabaseError:
            return Response({'success': False}, status=503)

        return Response({'success': True, 'reference': str(inquiry.reference)}, status=201 if created else 200)
