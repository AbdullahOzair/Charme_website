"""
Payment URLs for multiple gateways.
"""

from django.urls import path
from . import views, safepay_views

app_name = 'payments'

urlpatterns = [
    path('safepay/capabilities/', safepay_views.RaastAvailabilityView.as_view(), name='safepay-capabilities'),
    path('safepay/<str:order_number>/raast/', safepay_views.RaastCheckoutView.as_view(), name='raast-checkout'),
    path('safepay/webhook/', safepay_views.SafepayWebhookView.as_view(), name='safepay-webhook'),
    path('safepay/<str:order_number>/checkout/', safepay_views.SafepayCheckoutView.as_view(), name='safepay-checkout'),
    path('safepay/<str:order_number>/status/', safepay_views.SafepayStatusView.as_view(), name='safepay-status'),

    # Stripe
    path('stripe/', views.LegacyPaymentDisabled.as_view(), name='stripe-create'),
    path('stripe/webhook/', views.StripeWebhookView.as_view(), name='stripe-webhook'),
    
    # Keep legacy routes for old clients but reject unverified callbacks and new sessions.
    # EasyPaisa
    path('easypaisa/', views.LegacyPaymentDisabled.as_view(), name='easypaisa-create'),
    path('easypaisa/callback/', views.LegacyPaymentDisabled.as_view(), name='easypaisa-callback'),
    
    # JazzCash
    path('jazzcash/', views.LegacyPaymentDisabled.as_view(), name='jazzcash-create'),
    path('jazzcash/callback/', views.LegacyPaymentDisabled.as_view(), name='jazzcash-callback'),
    
    # Cash on Delivery
    path('cod/', views.CODPaymentView.as_view(), name='cod-create'),
    
    # Admin verification
    path('verify/<int:payment_id>/', views.ManualVerificationView.as_view(), name='manual-verify'),
    path('pending/', views.PendingPaymentsView.as_view(), name='pending-list'),
    
    # Status
    path('<int:payment_id>/status/', views.PaymentStatusView.as_view(), name='status'),
]

