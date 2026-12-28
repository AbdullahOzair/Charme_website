import { useCallback, useEffect, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import { ArrowRight, Sparkles } from 'lucide-react';
import { paymentDetails } from '../services/safepay';
import './orderConfirmation.css';

export const orderPath = number => '/orders/' + encodeURIComponent(number);

export function isConfirmed(order) {
  return Boolean(order?.id && order.order_number && !order.requires_review &&
    ['pending', 'paid', 'shipped', 'delivered'].includes(order.status) &&
    (order.payment_status === 'succeeded' ||
      (order.payment_method === 'cod' && order.payment_status === 'pending')));
}

export default function OrderConfirmation({ order }) {
  const navigate = useNavigate();
  const dialog = useRef(null);
  const timer = useRef(null);
  const number = order.order_number;

  const proceed = useCallback(() => {
    if (timer.current === null) return;
    clearTimeout(timer.current);
    timer.current = null;
    navigate(orderPath(number), { replace: true, state: { confirmed: number } });
  }, [number, navigate]);

  useEffect(() => {
    const panel = dialog.current;
    panel.showModal();
    timer.current = setTimeout(proceed, 3000);
    return () => {
      clearTimeout(timer.current);
      timer.current = null;
      panel.close();
    };
  }, [proceed]);

  return (
    <dialog ref={dialog} className="order-confirmation" aria-labelledby="confirmation-title"
      onCancel={event => { event.preventDefault(); proceed(); }}>
      <div className="confirmation-mark" aria-hidden="true">
        <svg viewBox="0 0 100 100" fill="none">
          <circle cx="50" cy="50" r="46" pathLength="1" />
          <path d="M27 51 L43 67 L75 34" pathLength="1" />
        </svg>
        <Sparkles /><Sparkles />
      </div>
      <div role="status" className="confirmation-message">
        <p className="confirmation-label">Thank you for choosing us</p>
        <h1 id="confirmation-title">Order placed<br /><em>with love!</em></h1>
        <p>Thank you for making FlairCharmz a little part of your story.</p>
        <strong>Order #{number}</strong>
        <p>{paymentDetails(order).status}{order.payment_method === 'cod' && order.payment_status === 'pending' && ' on delivery'}</p>
      </div>
      <button type="button" onClick={proceed}>View Order Now <ArrowRight size={18} aria-hidden="true" /></button>
      <div className="confirmation-progress" aria-hidden="true" />
      <p>Taking you to your order details...</p>
    </dialog>
  );
}
