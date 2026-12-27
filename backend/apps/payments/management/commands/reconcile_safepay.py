"""Run from a scheduler, e.g. every five minutes. No payment creation or refunds."""
from datetime import timedelta
import time

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.payments import safepay, settlement
from apps.payments.models import Payment, PaymentAttempt


class Command(BaseCommand):
    help = 'Reconcile sandbox payments and release expired stock reservations.'

    def add_arguments(self, parser):
        parser.add_argument('--limit', type=int, default=40)
        parser.add_argument('--order', help='Inspect one order number, including completed attempts.')

    def handle(self, *args, **options):
        limit = options['limit']
        if not 1 <= limit <= 100:
            raise CommandError('Use a limit from 1 to 100.')
        now = timezone.now()
        payments = Payment.objects.filter(method=Payment.Method.SAFEPAY)
        if options['order']:
            payments = payments.filter(order__order_number=options['order'])
        attempts = PaymentAttempt.objects.filter(payment__in=payments).select_related('payment__order')
        if not options['order']:
            attempts = attempts.filter(
                Q(initializing=True) | Q(payment__order__reserved_until__lte=now) |
                Q(tracker__isnull=False, completed_at__isnull=True, created_at__gte=now - timedelta(days=7))
            )
        errors = 0
        for attempt in attempts.order_by('verified_at', 'pk')[:limit]:
            try:
                if attempt.initializing:
                    settlement.expire(attempt.payment_id)
                if attempt.tracker:
                    time.sleep(0.25)
                settlement.refresh(attempt)
            except (safepay.GatewayError, ValidationError):
                errors += 1
                self.stderr.write(f'{attempt.payment.order.order_number}: verification unavailable')
            payment = Payment.objects.select_related('order').get(pk=attempt.payment_id)
            self.stdout.write(f'{payment.order.order_number}: {payment.status} {payment.reconciliation_issue}')
        # A network outage must not block the local stock release schedule.
        due = payments.filter(order__reserved_until__lte=now).order_by('order__reserved_until')
        for payment in due[:limit]:
            try:
                settlement.expire(payment.pk)
                self.stdout.write(f'{payment.order.order_number}: reservation checked')
            except ValidationError:
                errors += 1
                self.stderr.write(f'{payment.order.order_number}: inventory needs review')
        if errors:
            raise CommandError(f'{errors} reconciliation checks need attention.')
