import logging

import requests
from django.conf import settings
from django.core.mail import EmailMessage, get_connection
from django.core.validators import validate_email
from django.utils import timezone

from .models import ContactMessage

logger = logging.getLogger(__name__)


def send_notification(*, provider, sender, recipient, subject, body, reference, reply_to=None):
    """Deliver a plain-text notification to a configured mailbox only."""
    validate_email(sender)
    validate_email(recipient)
    if provider == 'resend':
        if not settings.RESEND_API_KEY:
            raise ValueError('Missing Resend configuration')
        payload = {'from': sender, 'to': [recipient], 'subject': subject, 'text': body}
        if reply_to:
            payload['reply_to'] = reply_to
        response = requests.post(
            'https://api.resend.com/emails',
            headers={'Authorization': f'Bearer {settings.RESEND_API_KEY}', 'Idempotency-Key': reference},
            json=payload, timeout=(3, 6), allow_redirects=False,
        )
        if not 200 <= response.status_code < 300 or not response.json().get('id'):
            raise ValueError('Notification rejected')
    elif provider in ('smtp', 'django'):
        if settings.EMAIL_BACKEND.endswith('.console.EmailBackend'):
            raise ValueError('Console email disabled for private messages')
        email = EmailMessage(
            subject, body, sender, [recipient], reply_to=[reply_to] if reply_to else None,
            connection=get_connection(timeout=8),
        )
        if email.send() != 1:
            raise ValueError('Notification rejected')
    else:
        raise ValueError('Unknown notification provider')


def notify_inquiry(inquiry):
    """Send only after the inquiry is committed. Provider acceptance is tracked in admin."""
    notification = ContactMessage.Notification
    try:
        category = inquiry.get_inquiry_type_display()
        subject = f'[FlairCharmz Inquiry] {category} — {inquiry.name}'
        body = f"""New Customer Inquiry — FlairCharmz

Reference ID: {inquiry.reference}
Customer Name: {inquiry.name}
Customer Email: {inquiry.email}
Phone / WhatsApp: {inquiry.phone or '-'}
Inquiry Type: {category}
Order Number: {inquiry.order_number or '-'}
Subject: {inquiry.subject or '-'}
Submitted At: {timezone.localtime(inquiry.created_at).isoformat()}

Customer Message:

{inquiry.message}"""
        send_notification(
            provider=settings.CONTACT_EMAIL_PROVIDER, sender=settings.CONTACT_FROM_EMAIL,
            recipient=settings.CONTACT_TO_EMAIL, subject=subject, body=body,
            reference=str(inquiry.reference), reply_to=inquiry.email,
        )
        result = notification.SENT
    except Exception as exc:
        # Provider errors may include private message contents or credentials.
        logger.warning('Inquiry %s notification failed (%s)', inquiry.reference, type(exc).__name__)
        result = notification.FAILED

    ContactMessage.objects.filter(pk=inquiry.pk).update(
        email_notification_status=result, updated_at=timezone.now(),
    )
