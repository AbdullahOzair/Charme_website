import { useEffect, useState, lazy, Suspense } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import OrderItems, { orderStatus, rupees } from '../components/OrderItems';
import OrderConfirmation, { isConfirmed, orderPath } from '../components/OrderConfirmation';
import { paymentService } from '../services/api';
import { paymentLabel, paymentMessage, redirectToSafepay } from '../services/safepay';

const RaastPayment = lazy(() => import('../components/RaastPayment'));
const delays = [2000, 4000, 8000, 12000, 15000];

export default function PaymentReturn() {
  const { orderNumber } = useParams();
  const [search] = useSearchParams();
  const cancelled = search.get('cancelled') === '1';
  const [order, setOrder] = useState(null);
  const [checking, setChecking] = useState(true);
  const [retrying, setRetrying] = useState(false);
  const [error, setError] = useState('');
  const [celebrate, setCelebrate] = useState(false);
  const [refreshKey, setRefreshKey] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    let timer;
    let index = 0;
    setChecking(true);
    setCelebrate(false);
    setOrder(null);
    setError('');
    const check = async () => {
      try {
        const { data } = await paymentService.safepayStatus(orderNumber, controller.signal);
        if (controller.signal.aborted) return;
        if (data.order_number !== orderNumber || !data.id) throw new Error('Invalid order');
        setOrder(data);
        if (!cancelled && data.status === 'paid' && data.payment_status === 'succeeded' && isConfirmed(data)) {
          const key = 'confirmed:' + orderNumber;
          if (!sessionStorage.getItem(key)) {
            sessionStorage.setItem(key, '1');
            setCelebrate(true);
          }
        }
        if (data.payment_status === 'succeeded') {
          setChecking(false);
          return;
        }
        if (data.payment_method === 'raast') {
          setChecking(false);
          const rail = data.raast;
          if (rail && ['INITIATED', 'RECEIVED', 'AUTHORIZED', 'UNSPECIFIED'].includes(rail.status)
              && rail.expires_at * 1000 > Date.now()) {
            timer = setTimeout(check, delays[Math.min(index++, delays.length - 1)]);
          }
          return;
        }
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
  if (celebrate && paid && order.order_number === orderNumber) return <OrderConfirmation order={order} />;
  return (
    <div className="container-custom py-12">
      <section className="card max-w-lg mx-auto p-6 text-center space-y-5">
        <h1 className="text-2xl font-display font-semibold">Order #{orderNumber}</h1>
        <div role="status" aria-live="polite">
          {checking ? 'Checking your payment with Safepay…' : order && paymentLabel(order)}
          {order && <p className="mt-2 font-semibold">{orderStatus(order)} · {rupees(order.total)}</p>}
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
        {order?.payment_method === 'raast' && !checking && !paid && (
          <Suspense fallback={<p role="status">Loading Raast...</p>}>
            <RaastPayment order={order} refresh={() => setRefreshKey(key => key + 1)} />
          </Suspense>
        )}
        {order?.payment_method !== 'raast' && order?.can_retry && !checking && (
          <button type="button" disabled={retrying} className="btn-primary w-full" onClick={retry}>
            {retrying ? 'Opening Safepay…' : 'Retry payment'}
          </button>
        )}
        {order && !checking && (
          <details className="text-left">
            <summary className="cursor-pointer font-medium">Order details</summary>
            <OrderItems items={order.items} />
            <p>Subtotal {rupees(order.subtotal)}</p>
            {Number(order.discount) > 0 && <p>Discount −{rupees(order.discount)}</p>}
            <p>Shipping {rupees(order.shipping_cost)}</p>
            <strong>Total {rupees(order.total)}</strong>
          </details>
        )}
        {order && <Link className="btn-outline w-full" to={orderPath(order.order_number)}>View Order</Link>}
        <Link className="btn-outline w-full" to="/orders">My Orders</Link>
      </section>
    </div>
  );
}
