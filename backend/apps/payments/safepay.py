"""Safepay Payments 2.0 Express Checkout. Only the sandbox host is allowed."""
from dataclasses import dataclass
import hashlib
import hmac
import json
import re
from urllib.parse import parse_qs, urlencode, urlsplit

import requests
from django.conf import settings

SANDBOX = 'https://sandbox.api.getsafepay.com'
TRACKER = re.compile(r'track_[a-zA-Z0-9_-]{1,90}')
EVENTS = {'payment.succeeded', 'payment.failed', 'payment.refunded'}
STATES = {
    'TRACKER_STARTED', 'TRACKER_ENROLLED', 'TRACKER_AUTHORIZED', 'TRACKER_ENDED',
    'TRACKER_EXPIRED', 'TRACKER_CANCELLED', 'TRACKER_REFUNDED', 'TRACKER_PARTIAL_REFUND',
    'TRACKER_VOIDED', 'TRACKER_REVERSED', 'TRACKER_DISPUTED',
}


class GatewayError(Exception):
    """Only fixed messages and HTTP status codes may cross the gateway boundary."""


class Mismatch(GatewayError):
    pass


def configured():
    if (settings.SAFEPAY_ENVIRONMENT != 'sandbox' or settings.SAFEPAY_CURRENCY != 'PKR'
            or settings.SAFEPAY_BASE_URL.rstrip('/') != SANDBOX):
        return False
    if not settings.SAFEPAY_API_KEY.startswith('sec_'):
        return False
    for key in (settings.SAFEPAY_API_KEY, settings.SAFEPAY_SECRET_KEY, settings.SAFEPAY_WEBHOOK_SECRET):
        if not key or not key.isascii() or any(c.isspace() for c in key):
            return False
    for url in (settings.FRONTEND_URL, settings.BACKEND_URL):
        try:
            parsed = urlsplit(url)
            if (not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment
                    or parsed.path.rstrip('/') or parsed.port == 0 or '\\' in url
                    or any(c.isspace() for c in url)):
                return False
            if parsed.scheme != 'https' and not (
                parsed.scheme == 'http' and parsed.hostname in ('localhost', '127.0.0.1', '::1')
            ):
                return False
        except ValueError:
            return False
    return True


def request_data(method, path, payload=None, *, bearer=None):
    if not configured():
        raise GatewayError('Sandbox configuration unavailable')
    headers = {'Accept': 'application/json', 'Content-Type': 'application/json'}
    if bearer:
        headers['Authorization'] = 'Bearer ' + bearer
    else:
        headers['X-SFPY-MERCHANT-SECRET'] = settings.SAFEPAY_SECRET_KEY
    try:
        response = requests.request(
            method, SANDBOX + path, json=payload, allow_redirects=False, timeout=(3.05, 8),
            headers=headers,
        )
        if not 200 <= response.status_code < 300:
            raise GatewayError(f'Safepay HTTP {response.status_code}')
        body = response.json()
    except requests.Timeout:
        raise GatewayError('Safepay timed out') from None
    except (requests.RequestException, ValueError):
        raise GatewayError('Safepay response unavailable') from None
    if not isinstance(body, dict) or 'data' not in body or body.get('ok') is False:
        raise GatewayError('Invalid Safepay response')
    status = body.get('status', {})
    if not isinstance(status, dict) or status.get('errors'):
        raise GatewayError('Safepay rejected the request')
    return body['data']


def paisa(payment):
    amount = payment.amount * 100
    if (payment.currency != 'PKR' or payment.order.total != payment.amount
            or amount <= 0 or amount != amount.to_integral_value()):
        raise Mismatch('Invalid order amount or currency')
    return int(amount)


def validate_money(value, payment):
    if (not isinstance(value, dict) or value.get('currency') != 'PKR'
            or type(value.get('amount')) is not int or value['amount'] != paisa(payment)):
        raise Mismatch('Safepay amount or currency mismatch')


def intent(payment):
    return payment.gateway_response.get('intent', 'CYBERSOURCE')


def validate_tracker(tracker, attempt, *, reporting=False):
    if (not isinstance(tracker, dict) or not isinstance(tracker.get('token'), str)
            or not TRACKER.fullmatch(tracker['token'])):
        raise GatewayError('Invalid Safepay tracker')
    if attempt.tracker and tracker['token'] != attempt.tracker:
        raise Mismatch('Tracker mismatch')
    if tracker.get('environment') != 'sandbox' or tracker.get('mode') != 'payment':
        raise Mismatch('Safepay environment or mode mismatch')
    expected = intent(attempt.payment)
    if tracker.get('intent', 'CYBERSOURCE') != expected:
        raise Mismatch('Payment intent mismatch')
    client = tracker.get('client')
    if isinstance(client, dict):
        client = client.get('api_key')
    if client != settings.SAFEPAY_API_KEY:
        raise Mismatch('Merchant mismatch')
    totals = tracker.get('purchase_totals')
    if not isinstance(totals, dict):
        raise GatewayError('Missing Safepay totals')
    validate_money(totals.get('quote_amount'), attempt.payment)
    if expected != 'RAAST' or 'base_amount' in totals:
        validate_money(totals.get('base_amount'), attempt.payment)
    metadata = tracker.get('metadata')
    if reporting and not metadata:
        raise Mismatch('Missing Safepay order reference')
    if metadata is not None:
        if not isinstance(metadata, dict):
            raise GatewayError('Invalid Safepay metadata')
        value = metadata.get('order_id')
        if isinstance(value, dict):
            value = value.get('value')
        if (reporting or 'order_id' in metadata) and value != attempt.payment.order.order_number:
            raise Mismatch('Safepay reference mismatch')
    if not isinstance(tracker.get('state'), str) or tracker['state'] not in STATES:
        raise GatewayError('Unknown Safepay state')


def create_tracker(attempt):
    channel = intent(attempt.payment)
    data = request_data('POST', '/order/payments/v3/', {
        'merchant_api_key': settings.SAFEPAY_API_KEY, 'intent': channel,
        'mode': 'payment', 'entry_mode': 'raw', 'currency': 'PKR',
        'amount': paisa(attempt.payment), 'include_fees': False,
        'metadata': {'source': 'hosted', 'order_id': attempt.payment.order.order_number},
    })
    tracker = data.get('tracker') if isinstance(data, dict) else None
    validate_tracker(tracker, attempt)
    capabilities = data.get('capabilities')
    if channel == 'RAAST' and (not isinstance(capabilities, dict) or capabilities.get('RAAST') is not True):
        raise GatewayError('Raast is unavailable for this merchant')
    if isinstance(capabilities, dict) and capabilities.get(channel) is False:
        raise GatewayError('Payment method unavailable')
    if tracker['state'] != 'TRACKER_STARTED':
        raise GatewayError('Unexpected initial tracker state')
    return tracker['token']


def passport():
    token = request_data('POST', '/client/passport/v1/token')
    if not isinstance(token, str) or not re.fullmatch(r'[A-Za-z0-9_+/=.-]{1,4096}', token):
        raise GatewayError('Invalid Safepay authentication token')
    return token


def checkout_url(attempt):
    if intent(attempt.payment) != 'CYBERSOURCE' or not TRACKER.fullmatch(attempt.tracker or ''):
        raise GatewayError('Invalid card tracker')
    token = passport()
    base = settings.FRONTEND_URL.rstrip('/') + '/payment/return/' + attempt.payment.order.order_number
    params = {
        'tracker': attempt.tracker, 'tbt': token, 'environment': 'sandbox', 'source': 'hosted',
        'redirect_url': base, 'cancel_url': base + '?cancelled=1',
    }
    url = SANDBOX + '/embedded/?' + urlencode(params)
    parsed = urlsplit(url)
    if (parsed.scheme != 'https' or parsed.netloc != 'sandbox.api.getsafepay.com'
            or parsed.path != '/embedded/' or parsed.fragment or
            parse_qs(parsed.query) != {key: [value] for key, value in params.items()}):
        raise GatewayError('Invalid hosted checkout URL')
    return url


@dataclass(frozen=True)
class Report:
    state: str
    charge: str = ''


def fetch_report(attempt):
    if not TRACKER.fullmatch(attempt.tracker or ''):
        raise GatewayError('Invalid tracker')
    data = request_data('GET', '/reporter/api/v1/payments/' + attempt.tracker)
    if not isinstance(data, dict):
        raise GatewayError('Invalid Safepay report')
    # Express Checkout documents a nested tracker. Fetch Tracker also
    # documents a flat data object containing the merchant and charge.
    tracker = data.get('tracker', data)
    validate_tracker(tracker, attempt, reporting=True)
    state = tracker['state']
    charge = data.get('charge') or tracker.get('charge')
    reference = ''
    if charge:
        if not isinstance(charge, dict) or charge.get('tracker') != attempt.tracker:
            raise Mismatch('Charge reference mismatch')
        validate_money(charge.get('amount'), attempt.payment)
        reference = charge.get('token')
        if not isinstance(reference, str) or not re.fullmatch(r'ch_[a-zA-Z0-9_-]{1,90}', reference):
            raise GatewayError('Invalid charge reference')
    return Report(state, reference)


def signed_event(raw, signature):
    if not configured() or not re.fullmatch(r'[0-9a-fA-F]{128}', signature or '') or len(raw) > 65536:
        raise ValueError('Invalid signature')
    secret = settings.SAFEPAY_WEBHOOK_SECRET.encode()
    expected = hmac.new(secret, raw, hashlib.sha512).hexdigest()
    event = json.loads(raw)
    if not hmac.compare_digest(expected, signature.lower()):
        # The official Python SDK also accepts the compact JSON serialization.
        compact = json.dumps(event, separators=(',', ':')).encode()
        expected = hmac.new(secret, compact, hashlib.sha512).hexdigest()
        if not hmac.compare_digest(expected, signature.lower()):
            raise ValueError('Invalid signature')
    if (not isinstance(event, dict) or event.get('version') != '2.0.0'
            or event.get('merchant_api_key') != settings.SAFEPAY_API_KEY
            or not isinstance(event.get('token'), str)
            or not re.fullmatch(r'evt_[a-zA-Z0-9_-]{1,90}', event['token'])
            or not isinstance(event.get('type'), str) or event['type'] not in EVENTS
            or not isinstance(event.get('data'), dict)
            or not isinstance(event['data'].get('tracker'), str)
            or not TRACKER.fullmatch(event['data']['tracker'])):
        raise ValueError('Invalid event')
    return event


def validate_event(event, attempt):
    data = event['data']
    if data.get('intent', 'CYBERSOURCE') != intent(attempt.payment):
        raise Mismatch('Webhook payment intent mismatch')
    metadata = data.get('metadata', {})
    if not isinstance(metadata, dict) or data.get('environment', 'sandbox') != 'sandbox':
        raise Mismatch('Invalid webhook environment or metadata')
    if metadata.get('order_id', attempt.payment.order.order_number) != attempt.payment.order.order_number:
        raise Mismatch('Webhook order mismatch')
    if event['type'] == 'payment.succeeded':
        if data.get('state') != 'TRACKER_ENDED' or metadata.get('order_id') != attempt.payment.order.order_number:
            raise Mismatch('Invalid successful payment event')
        validate_money(data, attempt.payment)
    elif 'amount' in data:
        validate_money(data, attempt.payment)
    elif 'currency' in data and data['currency'] != 'PKR':
        raise Mismatch('Webhook currency mismatch')
    if event['type'] == 'payment.refunded' and (
        data.get('state') not in ('TRACKER_REFUNDED', 'TRACKER_PARTIAL_REFUND')
        or data.get('currency') != 'PKR' or type(data.get('refund_amount')) is not int
        or not 0 < data['refund_amount'] <= paisa(attempt.payment)
    ):
        raise Mismatch('Invalid refund event')
