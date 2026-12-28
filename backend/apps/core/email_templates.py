"""Shared rendering and trusted, absolute navigation for transactional email."""
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from django.conf import settings
from django.template.loader import render_to_string
from django.urls import reverse


@dataclass
class BrandedEmail:
    subject: str
    html: str
    text: str
    attachments: list = field(default_factory=list)


def public_origin(value, fallback):
    url = urlsplit(value)
    if (url.scheme == 'https' and url.hostname and '.' in url.hostname
            and not url.username and not url.password and not url.query and not url.fragment
            and url.path in ('', '/')):
        return value.rstrip('/')
    return fallback


def admin_url(instance):
    origin = public_origin(settings.BACKEND_URL, 'https://charme-website.onrender.com')
    prefix = f'admin:{instance._meta.app_label}_{instance._meta.model_name}'
    if instance._state.adding:
        return origin + reverse(prefix + '_changelist')
    return origin + reverse(prefix + '_change', args=[instance.pk])


def is_customer_email(kind):
    return kind not in ('owner_new_order', 'owner_contact_inquiry', 'owner_test')


def render_email(kind, context, attachments=None):
    site = public_origin(settings.FRONTEND_URL, 'https://flaircharmz.com')
    context = {**context, 'site': site, 'customer': is_customer_email(kind)}
    html = render_to_string(f'emails/{kind}.html', context)
    text = render_to_string('emails/base.txt', context).strip()
    return BrandedEmail(context['subject'], html, text, attachments or [])
