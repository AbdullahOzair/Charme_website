import { paymentService } from './api';

export function paymentMessage(error, fallback) {
  const detail = error.response?.data?.error;
  const message = typeof detail === 'string' ? detail : detail?.message;
  return error.response?.status < 500 && message ? message : fallback;
}

export async function redirectToSafepay(orderNumber) {
  const { data } = await paymentService.startSafepay(orderNumber);
  const url = new URL(data.checkout_url);
  const params = url.searchParams;
  if (url.origin !== 'https://sandbox.api.getsafepay.com' || url.pathname !== '/embedded/' ||
      url.username || url.password || url.hash || params.get('environment') !== 'sandbox' ||
      params.get('source') !== 'hosted' || !params.get('tracker') || !params.get('tbt')) {
    throw new Error('Invalid checkout URL');
  }
  window.location.assign(url.href);
}

export function paymentLabel(order) {
  if (order.requires_review) return 'Payment under review';
  if (!order.payment_method) return 'Payment not set up';
  if (order.payment_method === 'cod') {
    return order.payment_status === 'succeeded' ? 'Cash on Delivery · Paid' : 'Cash on Delivery · Payment due';
  }
  const status = {
    pending: 'Awaiting payment', processing: 'Verifying payment', succeeded: 'Payment verified',
    failed: 'Payment failed', cancelled: 'Payment cancelled', expired: 'Reservation expired',
    refunded: 'Refunded', partial_refund: 'Partially refunded', review: 'Payment under review',
  };
  const method = order.payment_method === 'raast' ? 'Raast' : order.payment_method === 'safepay' ? 'Safepay' : order.payment_method;
  return method + ' · ' + (status[order.payment_status] || 'Status unavailable');
}
