import { Link } from 'react-router-dom';
import { ArrowRight, ShoppingBag } from 'lucide-react';
import { orderStatus } from './OrderItems';
import { paymentDetails } from '../services/safepay';
import './orderJourney.css';

export const orderDate = value => new Date(value).toLocaleDateString('en-PK', {
  day: 'numeric', month: 'long', year: 'numeric',
});

export function Status({ order }) {
  const state = order.status === 'pending' && order.payment_method === 'cod' ? 'placed' : order.status;
  return <span className={'order-badge order-' + state}>{orderStatus(order)}</span>;
}

export function Timeline({ order, detailed = false }) {
  const { status, payment_status: payment } = order;
  const { status: paymentText } = paymentDetails(order);
  if (status === 'cancelled' || ['cancelled', 'failed', 'expired', 'review', 'refunded', 'partial_refund'].includes(payment)
    || order.requires_review) {
    return <p className="order-exception">{status === 'cancelled' ? 'Order cancelled' : paymentText}</p>;
  }
  if (status === 'pending' && order.payment_method !== 'cod') {
    return <p className="order-exception">{paymentText}</p>;
  }
  const steps = ['Order placed', 'Shipped', 'Delivered'];
  const current = ['shipped', 'delivered'].indexOf(status) + 1;
  return (
    <ol className={'order-timeline' + (detailed ? ' order-timeline-full' : '')} aria-label="Order progress">
      {steps.map((label, index) => (
        <li key={label} aria-current={index === current ? 'step' : undefined}
          className={index <= current ? 'reached' : ''}>
          <span className="sr-only">{index < current ? 'Completed' : index === current ? 'Current' : 'Upcoming'} </span>
          {label}
          {detailed && index === 0 && <time dateTime={order.created_at}>{orderDate(order.created_at)}</time>}
        </li>
      ))}
    </ol>
  );
}

export function OrderState({ query, filtered = false, detail = false, reset }) {
  if (query.isPending) {
    return (
      <div role="status" className="order-loading">
        <span className="sr-only">Loading your orders...</span>
        <div /><div />
      </div>
    );
  }
  if (query.isError) {
    return (
      <section className="order-state" role="alert">
        <h2>{detail ? "We couldn't load this order." : "We couldn't load your orders."}</h2>
        <button type="button" className="order-button" onClick={() => query.refetch()}>Retry</button>
      </section>
    );
  }
  if (filtered) {
    return (
      <section className="order-state">
        <h2>No matching orders.</h2>
        <button type="button" className="order-text-link" onClick={reset}>Clear search and filters</button>
      </section>
    );
  }
  return (
    <section className="order-state">
      <ShoppingBag size={40} strokeWidth={1.25} aria-hidden="true" />
      <h2>Your little treasures <em>await.</em></h2>
      <p>You haven't placed an order yet. Discover something that feels uniquely yours.</p>
      <div className="order-actions">
        <Link className="order-button" to="/shop">Explore Collections <ArrowRight aria-hidden="true" /></Link>
        <Link className="order-text-link" to="/configurator">Design Your Own <ArrowRight aria-hidden="true" /></Link>
      </div>
    </section>
  );
}
