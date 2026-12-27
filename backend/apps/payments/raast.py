"""Raast sandbox only. Never persist a payer's IBAN, Raast ID or passport."""
import hashlib
import re
from uuid import uuid4

from django.conf import settings
from django.core.cache.backends.locmem import LocMemCache
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.orders.checkout import atomic_write
from . import safepay, settlement
from .models import Payment

cache = LocMemCache("safepay-capabilities", {})

ACTIVE = {'INITIATED', 'RECEIVED', 'AUTHORIZED', 'UNSPECIFIED'}
FAILED = {'CANCELLED', 'REJECTED', 'FAILED'}
PAID = {'CAPTURED', 'SETTLED'}


def capability_key():
    credentials = settings.SAFEPAY_API_KEY + ':' + settings.SAFEPAY_SECRET_KEY
    return 'sandbox-capabilities:' + hashlib.sha256(credentials.encode()).hexdigest()


def capabilities():
    if not safepay.configured():
        return {}
    key = capability_key()
    cached = cache.get(key)
    if cached is not None:
        return cached
    if not cache.add(key, {}, timeout=10):
        return {}
    try:
        data = safepay.request_data('POST', '/order/payments/v3/', {
            'merchant_api_key': settings.SAFEPAY_API_KEY, 'intent': 'CYBERSOURCE', 'mode': 'payment',
            'entry_mode': 'raw', 'currency': 'PKR', 'amount': 12500,
            'metadata': {'source': 'hosted', 'order_id': 'CHECK-' + uuid4().hex[:12]},
        })
        tracker = data['tracker']
        if (tracker.get('environment') != 'sandbox' or tracker.get('intent') != 'CYBERSOURCE'
                or tracker.get('client') != settings.SAFEPAY_API_KEY):
            return {}
        flags = {k: data['capabilities'].get(k) is True for k in ('CYBERSOURCE', 'RAAST')}
    except (safepay.GatewayError, KeyError, TypeError, AttributeError):
        return {}
    cache.set(key, flags, timeout=600)
    return flags


def available():
    return settings.SAFEPAY_RAAST_ENABLED and capabilities().get('RAAST') is True


def validate_payer(data):
    kind = data.get('identifier_kind')
    value = data.get('identifier')
    if kind not in ('IBAN', 'RAAST_ID') or not isinstance(value, str) or len(value) > 40:
        raise ValidationError('Enter a valid IBAN or Raast ID.')
    identifier = value.replace(' ', '').upper()
    pattern = r'PK[0-9]{2}[A-Z]{4}[A-Z0-9]{16}' if kind == 'IBAN' else r'03[0-9]{9}'
    if not re.fullmatch(pattern, identifier):
        raise ValidationError('Check your Pakistani IBAN or registered Raast mobile number.')
    return {'identifier_kind': kind, 'identifier': identifier}


def rail_request(attempt, payload=None):
    if not safepay.TRACKER.fullmatch(attempt.tracker or ''):
        raise safepay.GatewayError('Invalid tracker')
    path = '/order/payments/v3/' + attempt.tracker
    data = safepay.request_data('POST' if payload else 'GET', path if payload else path + '/status',
                               payload, bearer=safepay.passport())
    tracker = data.get('tracker') if isinstance(data, dict) else None
    if (not isinstance(tracker, dict) or tracker.get('token') != attempt.tracker
            or tracker.get('intent') != 'RAAST' or tracker.get('mode') != 'payment'
            or tracker.get('environment', 'sandbox') != 'sandbox'):
        raise safepay.Mismatch('Raast tracker mismatch')
    if 'purchase_totals' in tracker and not isinstance(tracker['purchase_totals'], dict):
        raise safepay.GatewayError('Invalid Raast totals')
    if 'purchase_totals' in tracker:
        safepay.validate_money(tracker['purchase_totals'].get('quote_amount'), attempt.payment)
    if not isinstance(tracker.get('state'), str) or tracker['state'] not in safepay.STATES:
        raise safepay.GatewayError('Invalid Raast tracker state')
    return tracker


def read_rail(tracker, previous=None):
    rail = tracker.get('raast_payment')
    if not isinstance(rail, dict) or rail.get('kind') not in ('DYNAMIC_QR', 'RTP'):
        raise safepay.GatewayError('Missing Raast payment details')
    state = rail.get('status')
    if not isinstance(state, str) or state not in ACTIVE | FAILED | PAID | {'REFUNDED', 'REVERSED'}:
        raise safepay.GatewayError('Unknown Raast status')
    expiry = rail.get('expires_at', {})
    seconds = expiry.get('seconds') if isinstance(expiry, dict) else None
    if seconds is None and previous:
        seconds = previous.get('expires_at')
    if type(seconds) is not int or not 0 < seconds < 4102444800:
        raise safepay.GatewayError('Invalid Raast expiry')
    info = {'kind': rail['kind'], 'status': state, 'expires_at': seconds}
    if rail['kind'] == 'DYNAMIC_QR' and state in ACTIVE:
        qr = rail.get('qr_code') or {}
        if not isinstance(qr, dict):
            raise safepay.GatewayError('Invalid QR payload')
        code = qr.get('code') or (previous or {}).get('qr')
        if not isinstance(code, str) or not 0 < len(code) <= 2048:
            raise safepay.GatewayError('Missing QR payload')
        info['qr'] = code
    return info


def current_rail(payment):
    info = payment.gateway_response.get('raast')
    if not info or payment.completed_at or payment.reconciliation_issue or payment.status in settlement.FINAL:
        return None
    if info['status'] in ACTIVE and info['expires_at'] <= timezone.now().timestamp():
        return {**info, 'status': 'EXPIRED', 'qr': None}
    return info


@atomic_write
def record_rail(attempt, info, previous):
    payment = settlement.locked_payment(attempt.payment_id)
    latest = payment.attempts.first()
    if (payment.completed_at or payment.reconciliation_issue or latest.pk != attempt.pk
            or payment.gateway_response.get('raast') != previous):
        return
    payment.gateway_response['raast'] = info
    if info['status'] in FAILED:
        payment.status = Payment.Status.CANCELLED if info['status'] == 'CANCELLED' else Payment.Status.FAILED
        latest.status = payment.status
        latest.failure_reason = 'Raast ' + info['status'].lower()
        latest.save(update_fields=['status', 'failure_reason'])
    elif info['status'] in ACTIVE and info['expires_at'] <= timezone.now().timestamp():
        payment.status = Payment.Status.EXPIRED
    elif info['status'] in ('RECEIVED', 'AUTHORIZED'):
        payment.status = Payment.Status.PROCESSING
    payment.save(update_fields=['gateway_response', 'status', 'updated_at'])


def poll(payment):
    attempt = payment.attempts.first()
    previous = payment.gateway_response.get('raast')
    if not attempt.tracker or not previous or attempt.initializing:
        settlement.expire(payment.pk)
        return
    tracker = rail_request(attempt)
    if tracker['state'] != 'TRACKER_STARTED':
        settlement.refresh(attempt)
        return
    info = read_rail(tracker, previous)
    if info['status'] in PAID | {'REFUNDED', 'REVERSED'}:
        # A rail status alone is insufficient to confirm a payment.
        settlement.refresh(attempt)
    else:
        record_rail(attempt, info, previous)
        settlement.expire(payment.pk)


def initiate(payment, payer=None):
    if not available():
        raise ValidationError('Raast is currently unavailable.')
    if safepay.intent(payment) != 'RAAST':
        raise ValidationError('This order uses card checkout.')
    latest = payment.attempts.first()
    if latest.tracker:
        settlement.refresh(latest)
        payment.refresh_from_db()
        if payment.completed_at or payment.reconciliation_issue:
            raise ValidationError('Check the payment status before retrying.')
        if payment.gateway_response.get('raast'):
            poll(payment)
            payment.refresh_from_db()
    previous = payment.gateway_response.get('raast')
    info = current_rail(payment)
    if info and info['status'] == 'EXPIRED' and info['kind'] == 'RTP':
        raise ValidationError('Check the status of the previous request before retrying.')
    if info and info['status'] in ACTIVE:
        if not payer or info['kind'] == 'RTP':
            return info
        if info['status'] != 'INITIATED':
            raise ValidationError('Your payment is being processed.')
    settlement.expire(payment.pk)
    attempt = settlement.claim_attempt(payment.pk, expected_rail=previous)
    if not attempt.tracker:
        try:
            attempt.tracker = safepay.create_tracker(attempt)
            if not settlement.save_tracker(attempt):
                raise safepay.GatewayError('Payment initialization interrupted')
        except safepay.GatewayError as exc:
            cache.delete(capability_key())
            settlement.finish_initialization(attempt, exc)
            raise
    kind = 'RTP' if payer else 'DYNAMIC_QR'
    rail = {'kind': kind, 'expiry_in_minutes': 15}
    if payer:
        rail['payer'] = payer
    payload = {'payload': {'raast': rail}}
    if previous and latest.pk == attempt.pk:
        payload['action'] = 'CREATE_RAAST_PAYMENT'
    try:
        tracker = rail_request(attempt, payload)
        info = read_rail(tracker)
        if info['kind'] != kind or tracker['state'] != 'TRACKER_STARTED':
            raise safepay.Mismatch('Unexpected Raast initiation response')
    except safepay.GatewayError:
        # An ambiguous response may still represent an active request.
        settlement.finish_initialization(attempt, safepay.Mismatch('Raast initiation needs reconciliation'))
        raise
    if not settlement.finish_initialization(attempt, rail=info):
        raise ValidationError('Check your payment status.')
    payment.refresh_from_db()
    return current_rail(payment)
