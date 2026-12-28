import { useState } from 'react';
import { Box } from 'lucide-react';
import OrderImage from './OrderImage';

import DesignViewer from './OrderDesignViewer';

export const rupees = amount => 'Rs. ' + Number(amount).toLocaleString('en-PK', {
  minimumFractionDigits: 2, maximumFractionDigits: 2,
});

export function orderStatus(order) {
  if (order.status === 'pending') return order.payment_method === 'cod' ? 'Order placed' : 'Awaiting payment';
  if (order.status === 'paid') return 'Order placed';
  return order.status_display;
}

function Customization({ design }) {
  const { bead_count, length, components, ring_color, charms } = design;
  return (
    <details className="order-customization">
      <summary>Customization details</summary>
      <p>
        {design.reference && <span>Design #{design.reference} &middot; </span>}
        {bead_count != null && <span>{bead_count} {bead_count === 1 ? 'bead' : 'beads'} per bracelet </span>}
        {length && <span>&middot; {length} cm </span>}
        {charms.length > 0 && ring_color && <span>&middot; {ring_color} charm rings</span>}
      </p>
      {components.length ? components.map((part, index) => (
        <div key={index} className="order-component">
          <span>{part.kind === 'selectedMaterial' ? 'Material \u00b7 ' : ''}{part.name}
            {part.quantity > 1 && ' \u00d7 ' + part.quantity}
            {part.color && ' \u00b7 ' + part.color}
          </span>
          {part.price != null && part.kind !== 'category' && part.kind !== 'selectedColor' && <span>
            {part.quantity > 1 && rupees(part.price) + ' each \u00b7 '}
            {rupees(part.subtotal ?? part.price)}
          </span>}
        </div>
      )) : <p>Component details are unavailable for this order.</p>}
      {charms.map((charm, index) => charm.variantColor && (
        <p key={index}>Charm {index + 1} &middot; {charm.variantColor}</p>
      ))}
    </details>
  );
}

function Item({ item, inspection }) {
  const [showViewer, setShowViewer] = useState(false);
  const design = item.customization;
  return (
    <article className="order-item">
      <OrderImage src={item.product_image} alt={item.product_name}
        className={inspection ? 'order-large-image' : 'w-16 h-16 shrink-0'} />
      <div>
        <h3>{item.product_name}</h3>
        {design && <p>Custom design{design.length && ' \u00b7 ' + design.length + ' cm'}</p>}
        <p>Qty {item.quantity} &middot; {rupees(item.product_price)} each</p>
        {design && <Customization design={design} />}
        {inspection && design?.can_view_3d && (
          <button type="button" className="order-text-link" onClick={() => setShowViewer(true)}>
            <Box size={18} aria-hidden="true" /> View 3D Design
          </button>
        )}
      </div>
      <strong>{rupees(item.subtotal)}</strong>
      {showViewer && <DesignViewer item={item} close={() => setShowViewer(false)} />}
    </article>
  );
}

export default function OrderItems({ items, inspection = false }) {
  return (
    <div className="order-items">
      {items.map(item => <Item key={item.id} item={item} inspection={inspection} />)}
    </div>
  );
}
