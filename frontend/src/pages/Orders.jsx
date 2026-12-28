import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { ArrowLeft, ArrowRight, Search } from 'lucide-react';
import OrderImage from '../components/OrderImage';
import { rupees } from '../components/OrderItems';
import { OrderState, Status, Timeline, orderDate } from '../components/OrderJourney';
import { orderPath } from '../components/OrderConfirmation';
import { orderService } from '../services/api';
import { paymentLabel } from '../services/safepay';
import useAuthStore from '../stores/authStore';

const filters = {
  '': 'All Orders', placed: 'Order Placed', pending: 'Awaiting Payment',
  shipped: 'Shipped', delivered: 'Delivered', cancelled: 'Cancelled',
};

function OrderCard({ order }) {
  const count = order.items.reduce((sum, item) => sum + item.quantity, 0);
  const previews = order.items.slice(0, 3);
  const extra = count - previews.length;
  return (
    <article className="order-card">
      <div className="order-heading">
        <div>
          <h2>Order #{order.order_number}</h2>
          <time dateTime={order.created_at}>{orderDate(order.created_at)}</time>
        </div>
        <Status order={order} />
      </div>
      <div className="order-card-body">
        <div className="order-previews">
          {previews.map(item => (
            <OrderImage key={item.id} className="order-thumbnail" src={item.product_image} alt={item.product_name} />
          ))}
          {extra > 0 && <span aria-label={extra + ' more items'}>+{extra}</span>}
        </div>
        <div className="order-info">
          <p>{count} {count === 1 ? 'item' : 'items'} &middot; {paymentLabel(order)}</p>
          <Timeline order={order} />
        </div>
        <div className="order-total">
          <strong>{rupees(order.total)}</strong>
          <Link className="order-button" to={orderPath(order.order_number)} aria-label={'View Order ' + order.order_number}>
            View Order <ArrowRight aria-hidden="true" />
          </Link>
        </div>
      </div>
    </article>
  );
}

export default function Orders() {
  const userId = useAuthStore(state => state.user?.id);
  const [params, setParams] = useSearchParams();
  const status = params.get('status') || '';
  const search = params.get('search') || '';
  const page = Math.max(1, parseInt(params.get('page'), 10) || 1);
  const [text, setText] = useState(search);

  useEffect(() => { setText(search); }, [search]);
  useEffect(() => {
    if (text.trim() === search) return;
    const timer = setTimeout(() => {
      const next = new URLSearchParams(params);
      next.delete('page');
      if (text.trim()) next.set('search', text.trim());
      else next.delete('search');
      setParams(next, { replace: true });
    }, 350);
    return () => clearTimeout(timer);
  }, [params, search, setParams, text]);

  const query = useQuery({
    queryKey: ['orders', userId, page, search, status],
    queryFn: async ({ signal }) => {
      const { data } = await orderService.getAll(page, { search, status }, signal);
      if (!Array.isArray(data.results)) throw new Error('Invalid order list');
      return data;
    },
    gcTime: 0, staleTime: 0, retry: false,
  });

  function changeFilter(value) {
    const next = new URLSearchParams(params);
    next.delete('page');
    if (value) next.set('status', value);
    else next.delete('status');
    setParams(next);
  }

  function changePage(number) {
    const next = new URLSearchParams(params);
    next.set('page', number);
    setParams(next);
    window.scrollTo(0, 0);
  }

  const orders = query.data?.results;
  return (
    <div className="order-page">
      <div className="container-custom order-wrap">
        <nav aria-label="Breadcrumb" className="order-breadcrumb">
          <Link to="/">Home</Link> / <Link to="/profile">My Account</Link> / <span aria-current="page">My Orders</span>
        </nav>
        <header className="order-title">
          <p className="order-label">Your little treasures</p>
          <h1>My <em>Orders</em></h1>
          <p>Every little treasure has a journey. Follow yours here.</p>
        </header>
        <div className="order-filters">
          <label>
            <Search size={18} aria-hidden="true" />
            <input aria-label="Search by order number" type="search" maxLength={20}
              placeholder="Search by order number..." value={text} onChange={event => setText(event.target.value)} />
          </label>
          <div role="group" aria-label="Order status">
            {Object.entries(filters).map(([key, label]) => (
              <button type="button" aria-pressed={status === key} key={key} onClick={() => changeFilter(key)}>{label}</button>
            ))}
          </div>
        </div>
        {query.isError || !orders?.length ? (
          <OrderState query={query} filtered={!!(status || search)} reset={() => { setText(''); setParams({}); }} />
        ) : (
          <>
            <div className="order-list">{orders.map(order => <OrderCard key={order.id} order={order} />)}</div>
            {(query.data.next || query.data.previous) && (
              <nav aria-label="Order pages" className="order-pagination">
                <button disabled={!query.data.previous} onClick={() => changePage(page - 1)}>
                  <ArrowLeft aria-hidden="true" /> Previous
                </button>
                <span>Page {page}</span>
                <button disabled={!query.data.next} onClick={() => changePage(page + 1)}>
                  Next <ArrowRight aria-hidden="true" />
                </button>
              </nav>
            )}
          </>
        )}
      </div>
    </div>
  );
}
