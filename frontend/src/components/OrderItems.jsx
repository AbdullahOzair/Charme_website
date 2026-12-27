import OrderImage from './OrderImage';

export const rupees = amount => 'Rs. ' + Number(amount).toLocaleString('en-PK', {
  minimumFractionDigits: 2, maximumFractionDigits: 2,
});

export function orderStatus(order) {
  if (order.status === 'pending') return order.payment_method === 'cod' ? 'Order placed' : 'Awaiting payment';
  if (order.status === 'paid') return 'Awaiting fulfillment';
  return order.status_display;
}

function Customization({ design }) {
  const { bead_count, length, components, ring_color, charms } = design;
  return (
    <details className="mt-3 text-sm text-neutral-700">
      <summary className="cursor-pointer font-medium text-rose-800">Customization details</summary>
      <div className="mt-2 space-y-2">
        <p>
          {design.legacy && <span className="block text-neutral-500">
            {design.saved_preview ? 'Saved design preview' : 'Original preview unavailable'}
          </span>}
          {bead_count != null && <span>{bead_count} {bead_count === 1 ? 'bead' : 'beads'} per bracelet </span>}
          {length && <span>· {length} cm </span>}
          {charms.length > 0 && ring_color && <span>· {ring_color} charm rings</span>}
        </p>
        {components.length ? components.map((part, index) => (
          <div key={index} className="flex flex-wrap justify-between gap-x-3">
            <span>{part.kind === 'selectedMaterial' ? 'Material · ' : ''}{part.name}
              {part.quantity > 1 && ' × ' + part.quantity}
              {part.color && ' · ' + part.color}
            </span>
            {part.price != null && part.kind !== 'category' && part.kind !== 'selectedColor' && <span>
              {part.quantity > 1 && rupees(part.price) + ' each · '}
              {rupees(part.subtotal ?? part.price)}
            </span>}
          </div>
        )) : <p>Component details are unavailable for this order.</p>}
        {charms.map((charm, index) => charm.variantColor && (
          <p key={index}>Charm {index + 1} · {charm.variantColor}</p>
        ))}
      </div>
    </details>
  );
}

export default function OrderItems({ items }) {
  return (
    <div className="space-y-3 text-left">
      {items.map(item => (
        <article key={item.id} className="p-3 bg-neutral-50 rounded-lg">
          <div className="flex flex-wrap items-center gap-3">
            <OrderImage src={item.product_image} alt={item.product_name} className="w-16 h-16 rounded-lg" />
            <div className="flex-1 min-w-[7rem] break-words">
              <p className="font-medium">{item.product_name}</p>
              {item.customization && <span className="text-xs text-rose-800">Custom Design</span>}
              <p className="text-sm text-neutral-600">Qty {item.quantity} · {rupees(item.product_price)} each</p>
            </div>
            <strong className="ml-auto">{rupees(item.subtotal)}</strong>
          </div>
          {item.customization && <Customization design={item.customization} />}
        </article>
      ))}
    </div>
  );
}
