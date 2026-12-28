"""Transactional delivery, shared by contact inquiries and confirmed orders."""
import logging
from datetime import timedelta, timezone as datetime_timezone
from email.utils import formataddr
from urllib.parse import quote

import requests
from django.conf import settings
from django.core.mail import EmailMultiAlternatives, get_connection
from django.core.validators import validate_email
from django.template.defaultfilters import date
from django.utils import timezone

from .email_templates import admin_url, is_customer_email, render_email
from .models import ContactMessage, EmailNotification

logger = logging.getLogger(__name__)


def _resend(message, sender, recipient, reply_to, entry):
    if not settings.RESEND_API_KEY:
        raise ValueError('Missing Resend configuration')
    payload = {
        'from': formataddr(('FlairCharmz', sender)), 'to': [recipient],
        'subject': message.subject, 'text': message.text, 'html': message.html,
    }
    if reply_to:
        payload['reply_to'] = reply_to
    if message.attachments:
        payload['attachments'] = message.attachments
    headers = {'Authorization': f'Bearer {settings.RESEND_API_KEY}', 'Idempotency-Key': entry.event_key}
    for attempt in (1, 2):
        entry.attempts = attempt
        try:
            response = requests.post(
                'https://api.resend.com/emails', headers=headers, json=payload,
                timeout=(3, 6), allow_redirects=False,
            )
        except (requests.Timeout, requests.ConnectionError):
            if attempt == 1:
                continue
            raise
        if response.status_code in (500, 502, 503, 504) and attempt == 1:
            continue
        if not 200 <= response.status_code < 300:
            entry.error_code = f'http_{response.status_code}'
            raise ValueError('Notification rejected')
        provider_id = response.json().get('id')
        if not isinstance(provider_id, str) or not provider_id or len(provider_id) > 128:
            raise ValueError('Missing provider ID')
        return provider_id


def _django(message, sender, recipient, reply_to, entry):
    if settings.EMAIL_BACKEND.endswith('.console.EmailBackend'):
        raise ValueError('Console email disabled for private messages')
    email = EmailMultiAlternatives(
        message.subject, message.text, formataddr(('FlairCharmz', sender)), [recipient],
        reply_to=[reply_to] if reply_to else None, connection=get_connection(timeout=8),
    )
    email.attach_alternative(message.html, 'text/html')
    entry.attempts = 1
    if email.send() != 1:
        raise ValueError('Notification rejected')


def _within_budget(kind):
    """Reserve capacity for both order messages and owner alerts before optional updates."""
    now = timezone.now().astimezone(datetime_timezone.utc)
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    counted = EmailNotification.objects.exclude(status=EmailNotification.Status.FAILED)
    optional = is_customer_email(kind) and kind != 'customer_order_confirmation'
    daily, monthly = (80, 2400) if optional else (100, 3000)
    return (counted.filter(created_at__gte=day).count() <= daily and
            counted.filter(created_at__gte=day.replace(day=1)).count() <= monthly)


def send_notification(*, provider, sender, recipient, kind, reference, render, reply_to=None):
    """Claim an event once, then render and send outside the business transaction."""
    status = EmailNotification.Status
    entry = None
    try:
        entry, created = EmailNotification.objects.get_or_create(event_key=reference, defaults={'kind': kind})
        if not created:
            return entry.status == status.ACCEPTED
        validate_email(sender)
        validate_email(recipient)
        if reply_to:
            validate_email(reply_to)
        if provider == 'resend':
            if not _within_budget(kind):
                entry.error_code = 'quota_reserved'
                raise ValueError('Reserved email allowance')
            entry.provider_id = _resend(render(), sender, recipient, reply_to, entry)
        elif provider in ('smtp', 'django'):
            _django(render(), sender, recipient, reply_to, entry)
        else:
            raise ValueError('Unknown notification provider')
        entry.status = status.ACCEPTED
        entry.save(update_fields=['status', 'provider_id', 'attempts', 'updated_at'])
        return True
    except Exception as exc:
        # Never include message contents, provider responses or credentials in logs.
        logger.warning('Notification %s failed (%s)', kind, type(exc).__name__)
        if entry is not None and entry.status == status.PENDING:
            entry.status = status.FAILED
            entry.error_code = entry.error_code or type(exc).__name__
            try:
                entry.save(update_fields=['status', 'attempts', 'error_code', 'updated_at'])
            except Exception:
                logger.warning('Notification status update unavailable')
        return False


def render_inquiry(inquiry, customer=False):
    category = inquiry.get_inquiry_type_display()
    context = {
        'inquiry': inquiry, 'category': category,
        'submitted': date(timezone.localtime(inquiry.created_at), 'j F Y, g:i A T'),
    }
    if customer:
        context.update(
            subject="We've received your little note \u2014 FlairCharmz",
            heading='Your message has reached us!',
            intro="Thank you for getting in touch with FlairCharmz. We've received your inquiry and look forward to helping you.",
            preheader='Thank you for writing to FlairCharmz.',
        )
        return render_email('customer_contact_acknowledgment', context)
    context.update(
        subject=f'New FlairCharmz Inquiry \u2014 {category}',
        heading='A little note has arrived.',
        intro='Someone has reached out to FlairCharmz.',
        preheader='A new customer inquiry is waiting for you.',
        cta_url=admin_url(inquiry), cta_label='View Inquiry in Admin',
        reply_url='mailto:' + quote(inquiry.email, safe='@'),
    )
    return render_email('owner_contact_inquiry', context)


def notify_inquiry(inquiry):
    """Keep the contact record's existing status separate from optional customer acknowledgments."""
    accepted = send_notification(
        provider=settings.CONTACT_EMAIL_PROVIDER, sender=settings.CONTACT_FROM_EMAIL,
        recipient=settings.CONTACT_TO_EMAIL, kind='owner_contact_inquiry',
        reference=str(inquiry.reference), reply_to=inquiry.email,
        render=lambda: render_inquiry(inquiry),
    )
    notification = ContactMessage.Notification
    try:
        ContactMessage.objects.filter(pk=inquiry.pk).update(
            email_notification_status=notification.SENT if accepted else notification.FAILED,
            updated_at=timezone.now(),
        )
        if accepted and settings.CUSTOMER_CONTACT_EMAIL_ENABLED:
            # One acknowledgment per address per day, in addition to the form's existing limits.
            recent = ContactMessage.objects.filter(
                email__iexact=inquiry.email, created_at__gte=inquiry.created_at - timedelta(days=1),
                pk__lt=inquiry.pk,
            )
            if recent.exists():
                return
            send_notification(
                provider=settings.CONTACT_EMAIL_PROVIDER, sender=settings.CONTACT_FROM_EMAIL,
                recipient=inquiry.email, kind='customer_contact_acknowledgment',
                reference=f'customer-contact/{inquiry.reference}', reply_to=settings.CONTACT_TO_EMAIL,
                render=lambda: render_inquiry(inquiry, customer=True),
            )
    except Exception as exc:
        logger.warning('Inquiry notification update failed (%s)', type(exc).__name__)
