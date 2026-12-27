"""Safepay attempt lifecycle. Network calls run outside all database locks."""
from datetime import timedelta

from django.db import connection, transaction
from django.db.models import F
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.orders.checkout import atomic_write, finish_reservation, release_reservation, restore_reservation
from apps.orders.models import Order
from . import safepay
from .models import Payment, PaymentAttempt, PaymentEvent

Status = Payment.Status
FINAL = {Status.SUCCEEDED, Status.REFUNDED, Status.PARTIAL_REFUND}
RETRYABLE = {Status.PENDING, Status.FAILED, Status.EXPIRED, Status.CANCELLED}
TERMINAL = {
    'TRACKER_CANCELLED': Status.CANCELLED,
    'TRACKER_EXPIRED': Status.EXPIRED,
    'TRACKER_REFUNDED': Status.REFUNDED,
    'TRACKER_PARTIAL_REFUND': Status.PARTIAL_REFUND,
}
REVIEW = {'TRACKER_DISPUTED', 'TRACKER_REVERSED', 'TRACKER_VOIDED'}


def locked_payment(pk):
    if connection.vendor == 'sqlite':
        Payment.objects.filter(pk=pk).update(id=F('id'))
    payment = Payment.objects.select_for_update().get(pk=pk, method=Payment.Method.SAFEPAY)
    payment.order = Order.objects.select_for_update().get(pk=payment.order_id)
    return payment


def flag(payment, reason):
    payment.reconciliation_issue = reason
    if payment.status not in FINAL:
        payment.status = Status.REVIEW


def expire_if_due(payment):
    order = payment.order
    now = timezone.now()
    if order.reserved_until and order.reserved_until <= now and payment.status not in FINAL:
        release_reservation(order)
        if not payment.reconciliation_issue:
            payment.status = Status.EXPIRED
        payment.save(update_fields=['status', 'updated_at'])


@atomic_write
def expire(payment_id):
    payment = locked_payment(payment_id)
    stale = payment.attempts.filter(initializing=True, initialization_started_at__lt=timezone.now() - timedelta(minutes=2))
    if stale.exists():
        # A worker died during setup. Do not assume a missing tracker means
        # that the provider never received the request.
        stale.update(initializing=False, status=Status.REVIEW, failure_reason='Interrupted payment setup')
        flag(payment, 'Interrupted payment setup. Check the sandbox dashboard.')
        payment.save()
    expire_if_due(payment)


@atomic_write
def record_report(attempt_id, report, event=None):
    if connection.vendor == 'sqlite':
        PaymentAttempt.objects.filter(pk=attempt_id).update(id=F('id'))
    payment = locked_payment(PaymentAttempt.objects.get(pk=attempt_id).payment_id)
    attempt = payment.attempts.select_for_update().get(pk=attempt_id)
    if event:
        _, created = PaymentEvent.objects.get_or_create(
            event_id=event['token'], defaults={'event_type': event['type'], 'attempt': attempt}
        )
        if not created:
            return
    now = timezone.now()
    current = payment.attempts.first().pk == attempt.pk
    state = report.state
    attempt.verified_at = now
    payment.verified_at = now
    if state == 'TRACKER_ENDED':
        if attempt.status in (Status.PARTIAL_REFUND, Status.REFUNDED):
            return
        if not attempt.completed_at:
            attempt.completed_at = now
            attempt.status = Status.SUCCEEDED
            attempt.failure_reason = ''
            attempt.charge_reference = report.charge or None
            if payment.completed_at:
                flag(payment, 'More than one successful payment attempt')
            elif not current or payment.order.released_at or payment.order.status != Order.Status.PENDING:
                flag(payment, 'Payment received after release, cancellation or replacement')
            elif payment.reconciliation_issue:
                flag(payment, 'Payment verified. Existing discrepancy requires review.')
            else:
                payment.status = Status.SUCCEEDED
                payment.completed_at = now
                payment.error_message = ''
                finish_reservation(payment.order)
                payment.order.status = Order.Status.PAID
                payment.order.save(update_fields=['status', 'updated_at'])
        elif report.charge and attempt.charge_reference and report.charge != attempt.charge_reference:
            flag(payment, 'Multiple charge references for this tracker')
        elif report.charge:
            attempt.charge_reference = report.charge
    elif state in ('TRACKER_REFUNDED', 'TRACKER_PARTIAL_REFUND'):
        if attempt.status == Status.REFUNDED:
            return
        attempt.status = TERMINAL[state]
        if current and payment.completed_at:
            payment.status = attempt.status
        else:
            flag(payment, 'Refund without a matching completed payment')
    elif attempt.completed_at or payment.completed_at:
        if state in REVIEW:
            flag(payment, 'Completed payment requires review: ' + state)
        else:
            return
    elif state in REVIEW:
        flag(payment, 'Gateway requires review: ' + state)
        attempt.status = Status.REVIEW
    elif state in TERMINAL:
        attempt.status = TERMINAL[state]
        if current and not payment.reconciliation_issue:
            payment.status = attempt.status
            release_reservation(payment.order)
    elif attempt.status in (Status.EXPIRED, Status.CANCELLED):
        return
    elif event and event['type'] == 'payment.failed':
        attempt.status = Status.FAILED
        attempt.failure_reason = 'Safepay reported a failed payment attempt'
        if current and not payment.reconciliation_issue and not payment.order.released_at:
            payment.status = Status.FAILED
            payment.error_message = attempt.failure_reason
    elif state == 'TRACKER_AUTHORIZED':
        attempt.status = Status.PROCESSING
        if current and not payment.order.released_at and not payment.reconciliation_issue:
            payment.status = Status.PROCESSING
    attempt.gateway_state = state
    attempt.save()
    payment.save()
    expire_if_due(payment)


def refresh(attempt, event=None):
    """Read the authoritative state, including when a browser claims success."""
    if not attempt.tracker:
        expire(attempt.payment_id)
        return
    try:
        report = safepay.fetch_report(attempt)
    except safepay.Mismatch as exc:
        with transaction.atomic():
            payment = locked_payment(attempt.payment_id)
            flag(payment, str(exc))
            payment.save()
        raise
    if event and event['type'] == 'payment.succeeded' and report.state not in {
        'TRACKER_ENDED', 'TRACKER_REFUNDED', 'TRACKER_PARTIAL_REFUND'
    }:
        raise safepay.GatewayError('Payment confirmation is pending')
    if event and event['type'] == 'payment.refunded' and report.state not in {
        'TRACKER_REFUNDED', 'TRACKER_PARTIAL_REFUND'
    }:
        raise safepay.GatewayError('Refund confirmation is pending')
    record_report(attempt.pk, report, event)


@atomic_write
def claim_attempt(payment_id, expected_rail=None):
    payment = locked_payment(payment_id)
    order = payment.order
    if (payment.status not in RETRYABLE or payment.reconciliation_issue
            or order.status != Order.Status.PENDING):
        raise ValidationError('This order is unavailable for payment. Check the order status.')
    attempt = payment.attempts.first()
    if payment.gateway_response.get('raast') != expected_rail:
        raise ValidationError('Payment changed. Refresh the status before continuing.')
    if attempt.initializing:
        raise ValidationError('Payment is already being prepared. Please check your order shortly.')
    if attempt.status in (Status.CANCELLED, Status.EXPIRED) or (
        attempt.status == Status.FAILED and not attempt.tracker
    ):
        attempt = PaymentAttempt.objects.create(payment=payment)
    restore_reservation(order)
    attempt.initializing = True
    attempt.initialization_started_at = timezone.now()
    attempt.save(update_fields=['initializing', 'initialization_started_at'])
    return attempt


@atomic_write
def finish_initialization(attempt, error=None, rail=None):
    payment = locked_payment(attempt.payment_id)
    current = payment.attempts.select_for_update().get(pk=attempt.pk)
    if not current.initializing or current.initialization_started_at != attempt.initialization_started_at:
        return False
    current.initializing = False
    if isinstance(error, safepay.Mismatch):
        flag(payment, str(error))
        current.status = Status.REVIEW
        current.failure_reason = str(error)
        payment.save()
    if not payment.completed_at and not payment.reconciliation_issue and payment.order.status == Order.Status.PENDING:
        if current.status in (Status.CANCELLED, Status.EXPIRED, Status.PROCESSING):
            current.save(update_fields=['initializing'])
            return False
        if error:
            current.failure_reason = str(error)
            current.status = Status.FAILED
            payment.status = Status.FAILED
            payment.error_message = str(error)
        else:
            if rail:
                payment.gateway_response['raast'] = rail
            current.status = Status.PENDING
            current.failure_reason = ''
            payment.status = Status.PENDING
            payment.error_message = ''
        payment.save()
        expire_if_due(payment)
    current.save()
    return payment.status == Status.PENDING and not payment.order.released_at


def save_tracker(attempt):
    return PaymentAttempt.objects.filter(
        pk=attempt.pk, initializing=True, initialization_started_at=attempt.initialization_started_at
    ).update(tracker=attempt.tracker)


def start_checkout(payment):
    if safepay.intent(payment) != 'CYBERSOURCE':
        raise ValidationError('This order uses Raast.')
    if not safepay.configured():
        raise safepay.GatewayError('Sandbox configuration unavailable')
    latest = payment.attempts.first()
    if latest.tracker:
        refresh(latest)
    expire(payment.pk)
    attempt = claim_attempt(payment.pk)
    try:
        if not attempt.tracker:
            # Persist the tracker before the passport request. A token timeout
            # can then be retried against the same tracker, never a second charge.
            attempt.tracker = safepay.create_tracker(attempt)
            if not save_tracker(attempt):
                raise safepay.GatewayError('Payment initialization interrupted')
        url = safepay.checkout_url(attempt)
    except safepay.GatewayError as exc:
        finish_initialization(attempt, exc)
        raise
    if not finish_initialization(attempt):
        raise ValidationError('Please check your order before continuing.')
    return url
