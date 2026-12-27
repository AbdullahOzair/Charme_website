from django.core.exceptions import RequestDataTooBig
from django.shortcuts import get_object_or_404
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.orders.serializers import OrderSerializer
from . import safepay, settlement
from .models import Payment, PaymentAttempt, PaymentEvent


class SafepayOrderView(APIView):
    permission_classes = [IsAuthenticated]

    def get_payment(self, request, order_number):
        return get_object_or_404(
            Payment.objects.select_related('order'), method=Payment.Method.SAFEPAY,
            order__order_number=order_number, order__user=request.user,
        )


class SafepayCheckoutView(SafepayOrderView):
    def post(self, request, order_number):
        payment = self.get_payment(request, order_number)
        try:
            url = settlement.start_checkout(payment)
        except safepay.GatewayError:
            return Response({'error': 'Payment could not start. Your order is saved. Check My Orders to retry.'},
                            status=503)
        return Response({'checkout_url': url}, headers={'Cache-Control': 'no-store'})


class SafepayStatusView(SafepayOrderView):
    def get(self, request, order_number):
        payment = self.get_payment(request, order_number)
        attempt = payment.attempts.first()
        if payment.status not in settlement.FINAL and not payment.reconciliation_issue:
            try:
                settlement.refresh(attempt)
            except safepay.GatewayError:
                settlement.expire(payment.pk)
        payment.refresh_from_db()
        return Response(OrderSerializer(payment.order).data, headers={'Cache-Control': 'no-store'})


class SafepayWebhookView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        if not safepay.configured():
            return Response(status=503)
        try:
            event = safepay.signed_event(request.body, request.headers.get('X-SFPY-SIGNATURE'))
        except (ValueError, RequestDataTooBig, RecursionError):
            return Response(status=400)
        attempt = PaymentAttempt.objects.select_related('payment__order').filter(
            tracker=event['data']['tracker'], payment__method=Payment.Method.SAFEPAY
        ).first()
        if not attempt:
            return Response(status=404)
        try:
            safepay.validate_event(event, attempt)
        except safepay.Mismatch:
            return Response(status=400)
        previous = PaymentEvent.objects.filter(event_id=event['token']).first()
        if previous:
            return Response(status=200 if previous.attempt_id == attempt.pk and previous.event_type == event['type'] else 400)
        try:
            settlement.refresh(attempt, event)
        except safepay.Mismatch:
            return Response(status=409)
        except safepay.GatewayError:
            return Response(status=503)
        return Response(status=200)
