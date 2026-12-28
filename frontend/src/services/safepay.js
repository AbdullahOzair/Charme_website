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
  const { method, status } = paymentDetails(order);
  return method ? method + ' \u00b7 ' + status : status;
}

export function paymentDetails(order) {
  const methods = {
    cod: 'Cash on Delivery', safepay: 'Safepay', raast: 'Raast', stripe: 'Stripe',
    easypaisa: 'Easypaisa', jazzcash: 'JazzCash',
  };
  const status = {
    pending: 'Awaiting payment', processing: 'Verifying payment', succeeded: 'Payment verified',
    failed: 'Payment failed', cancelled: 'Payment cancelled', expired: 'Reservation expired',
    refunded: 'Refunded', partial_refund: 'Partially refunded', review: 'Payment under review',
  };
  if (order.payment_method === 'cod') {
    status.pending = order.status === 'cancelled' ? 'Payment cancelled' : 'Payment due';
    status.succeeded = 'Paid';
  }
  return {
    method: methods[order.payment_method] || order.payment_method,
    status: order.requires_review ? 'Payment under review' :
      status[order.payment_status] || (order.payment_method ? 'Status unavailable' : 'Payment not set up'),
  };
}
