import { useEffect, useRef } from 'react';
import { Link, useLocation, useParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { ArrowLeft, ArrowRight, CheckCircle } from 'lucide-react';
import { business } from '../businessContact';
import OrderItems, { rupees } from '../components/OrderItems';
import { isConfirmed } from '../components/OrderConfirmation';
import { OrderState, Status, Timeline, orderDate } from '../components/OrderJourney';
import { orderService } from '../services/api';
import { paymentDetails } from '../services/safepay';
import useAuthStore from '../stores/authStore';

function Payment({ order }) {
  const { method, status } = paymentDetails(order);
  const paid = order.payment_status === 'succeeded' && !order.requires_review;
  const due = order.payment_status === 'pending' && order.status !== 'cancelled' && !order.requires_review;
  return (
    <section>
      <h2>Payment Details</h2>
      <dl>
        {method && <div><dt>Method</dt><dd>{method}</dd></div>}
        <div><dt>Payment status</dt><dd>{status}</dd></div>
        {paid && order.payment_amount != null && <div><dt>Amount paid</dt><dd>{rupees(order.payment_amount)}</dd></div>}
        {due && order.payment_amount != null && <div><dt>Amount due</dt><dd>{rupees(order.payment_amount)}</dd></div>}
      </dl>
      {order.can_retry && (
        <Link className="order-text-link" to={'/payment/return/' + encodeURIComponent(order.order_number)}>
          Check payment <ArrowRight aria-hidden="true" />
        </Link>
      )}
    </section>
  );
}

function Summary({ order }) {
  return (
    <section className="order-summary">
      <h2>Order Summary</h2>
      <dl>
        <div><dt>Item subtotal</dt><dd>{rupees(order.subtotal)}</dd></div>
        {Number(order.discount) > 0 && (
          <div><dt>Discount {order.coupon_code}</dt><dd>&minus;{rupees(order.discount)}</dd></div>
        )}
        <div><dt>Shipping</dt><dd>{rupees(order.shipping_cost)}</dd></div>
        <div><dt>Total</dt><dd>{rupees(order.total)}</dd></div>
      </dl>
    </section>
  );
}

function Journey({ order, confirmed }) {
  return (
    <>
      {confirmed && (
        <div role="status" className="order-confirmed">
          <CheckCircle aria-hidden="true" />
          <div><h2>Your order is confirmed!</h2><p>Thank you for choosing FlairCharmz.</p></div>
        </div>
      )}
      <section className="order-tracking">
        <div className="order-heading">
          <div>
            <h2>Order #{order.order_number}</h2>
            <time dateTime={order.created_at}>{orderDate(order.created_at)}</time>
          </div>
          <Status order={order} />
        </div>
        <Timeline order={order} detailed />
        {['pending', 'paid', 'shipped'].includes(order.status) &&
          !['cancelled', 'failed', 'expired', 'refunded', 'partial_refund', 'review'].includes(order.payment_status) &&
          !order.requires_review && <p>Tracking information will appear here once it becomes available.</p>}
      </section>
      <section className="order-purchases">
        <h2>Your Little Treasures</h2>
        <OrderItems items={order.items} inspection />
      </section>
      <div className="order-panels">
        <section>
          <h2>Delivery Details</h2>
          <address>
            <strong>{order.shipping_name}</strong>
            <p>{order.shipping_address}</p>
            <p>{order.shipping_city}</p>
            <p>{order.shipping_phone}</p>
          </address>
          {order.notes && <p className="order-notes">Order notes &middot; {order.notes}</p>}
        </section>
        <Payment order={order} />
      </div>
      <Summary order={order} />
    </>
  );
}

function Support() {
  return (
    <section className="order-support">
      <div className="container-custom order-wrap">
        <div>
          <h2>Need a little help?</h2>
          <p>We're here for you and your little treasures.</p>
        </div>
        <div className="order-actions">
          <Link to="/contact" className="order-button">Contact FlairCharmz <ArrowRight aria-hidden="true" /></Link>
          <a className="order-text-link" href={business.whatsapp} target="_blank" rel="noopener noreferrer">
            WhatsApp Us <ArrowRight aria-hidden="true" />
          </a>
        </div>
      </div>
    </section>
  );
}

export default function OrderDetailPage() {
  const { orderNumber } = useParams();
  const userId = useAuthStore(state => state.user?.id);
  const { state } = useLocation();
  const title = useRef(null);
  const query = useQuery({
    queryKey: ['order', userId, orderNumber],
    queryFn: async ({ signal }) => {
      const { data } = await orderService.getById(orderNumber, signal);
      if (data.order_number !== orderNumber || !Array.isArray(data.items)) throw new Error('Invalid order');
      return data;
    },
    gcTime: 0, staleTime: 0, retry: false,
  });

  useEffect(() => {
    window.scrollTo(0, 0);
    title.current?.focus({ preventScroll: true });
  }, [orderNumber]);

  return (
    <div className="order-page">
      <div className="container-custom order-wrap">
        <Link to="/orders" className="order-text-link"><ArrowLeft aria-hidden="true" /> Back to My Orders</Link>
        <header className="order-title">
          <h1 tabIndex={-1} ref={title}>Your Order <em>Journey</em></h1>
        </header>
        {query.isError || !query.data ? <OrderState query={query} detail /> :
          <Journey order={query.data} confirmed={state?.confirmed === orderNumber && isConfirmed(query.data)} />}
      </div>
      <Support />
    </div>
  );
}
