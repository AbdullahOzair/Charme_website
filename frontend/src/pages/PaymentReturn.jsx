import { useEffect, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { paymentService } from '../services/api';
import { paymentLabel, paymentMessage, redirectToSafepay } from '../services/safepay';

const delays = [2000, 4000, 8000, 12000, 15000];

export default function PaymentReturn() {
  const { orderNumber } = useParams();
  const [search] = useSearchParams();
  const cancelled = search.get('cancelled') === '1';
  const [order, setOrder] = useState(null);
  const [checking, setChecking] = useState(true);
  const [retrying, setRetrying] = useState(false);
  const [error, setError] = useState('');
  const [refreshKey, setRefreshKey] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    let timer;
    let index = 0;
    setChecking(true);
    setOrder(null);
    setError('');
    const check = async () => {
      try {
        const { data } = await paymentService.safepayStatus(orderNumber, controller.signal);
        if (controller.signal.aborted) return;
        setOrder(data);
        if (!cancelled && ['pending', 'processing'].includes(data.payment_status) &&
            !data.requires_review && index < delays.length) {
          timer = setTimeout(check, delays[index++]);
          return;
        }
      } catch (err) {
        if (controller.signal.aborted) return;
        setError(paymentMessage(err, 'We could not check your payment. Please try again.'));
      }
      setChecking(false);
    };
    check();
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [orderNumber, cancelled, refreshKey]);

  const retry = async () => {
    setRetrying(true);
    setError('');
    try {
      await redirectToSafepay(orderNumber);
    } catch (err) {
      setError(paymentMessage(err, 'Unable to open Safepay. Your order is saved.'));
      setRetrying(false);
    }
  };

  const paid = order?.payment_status === 'succeeded' && !order.requires_review;
  return (
    <div className="container-custom py-12">
      <section className="card max-w-lg mx-auto p-6 text-center space-y-5">
        <h1 className="text-2xl font-display font-semibold">Order #{orderNumber}</h1>
        <div role="status" aria-live="polite">
          {checking ? 'Checking your payment with Safepay…' : order && paymentLabel(order)}
          {order && <p className="mt-2 font-semibold">Rs. {order.total}</p>}
          {paid && <p className="mt-2">Your payment has been verified. Thank you for your order.</p>}
          {cancelled && order?.payment_status === 'pending' && !checking && (
            <p className="mt-2">You left checkout. You can resume this order below.</p>
          )}
        </div>
        {error && <p role="alert" className="text-red-700">{error}</p>}
        {!checking && !paid && (
          <button type="button" disabled={retrying} className="btn-outline w-full"
            onClick={() => setRefreshKey((key) => key + 1)}>Check payment status</button>
        )}
        {order?.can_retry && !checking && (
          <button type="button" disabled={retrying} className="btn-primary w-full" onClick={retry}>
            {retrying ? 'Opening Safepay…' : 'Retry payment'}
          </button>
        )}
        <Link className="btn-outline w-full" to="/orders">My Orders</Link>
      </section>
    </div>
  );
}
