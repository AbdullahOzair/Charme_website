/**
 * Checkout Page with complete pricing breakdown and coupon support
 */
import { useState, useEffect, useRef } from 'react';
import OrderImage from '../components/OrderImage';
import OrderConfirmation, { isConfirmed, orderPath } from '../components/OrderConfirmation';
import { useNavigate, Link } from 'react-router-dom';
import useCartStore from '../stores/cartStore';
import useAuthStore from '../stores/authStore';
import { orderService, cartService, paymentService } from '../services/api';
import { paymentMessage, redirectToSafepay } from '../services/safepay';
import toast from 'react-hot-toast';
import { refreshCatalog } from '../services/catalog';

const Checkout = () => {
  const navigate = useNavigate();
  const { user } = useAuthStore();
  const { fetchCart, isLoading } = useCartStore();
  const submission = useRef(false);
  const [loadError, setLoadError] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [savedOrder, setSavedOrder] = useState(null);
  const [completed, setCompleted] = useState(null);
  const storageKey = 'checkout:' + user?.id;
  const [loading, setLoading] = useState(false);
  const [paymentMethod, setPaymentMethod] = useState('cod');
  const [methods, setMethods] = useState(null);

  useEffect(() => {
    const controller = new AbortController();
    paymentService.capabilities(controller.signal)
      .then(({ data }) => { if (!controller.signal.aborted) setMethods(data); })
      .catch(() => { if (!controller.signal.aborted) setMethods({}); });
    return () => controller.abort();
  }, []);
  const [cartLoaded, setCartLoaded] = useState(false);
  
  // Coupon state
  const [couponCode, setCouponCode] = useState('');
  const [appliedCoupon, setAppliedCoupon] = useState(null);
  const [couponLoading, setCouponLoading] = useState(false);
  const [couponError, setCouponError] = useState('');
  
  // Pricing state from backend
  const [pricing, setPricing] = useState({
    subtotal: 0,
    discount: 0,
    shipping: 0,
    freeShippingThreshold: 2000,
    total: 0
  });
  
  const [formData, setFormData] = useState({
    first_name: user?.first_name || '',
    last_name: user?.last_name || '',
    email: user?.email || '',
    phone: user?.phone || '',
    address: '',
    city: '',
    state: '',
    postal_code: '',
    notes: '',
  });

  // Cart items from backend summary (source of truth)
  const [cartItems, setCartItems] = useState([]);

  const updateSummary = (data) => {
    setCartItems(data.items);
    setPricing({
      subtotal: Number(data.subtotal),
      discount: Number(data.discount),
      shipping: Number(data.shipping_cost),
      freeShippingThreshold: Number(data.free_shipping_threshold),
      total: Number(data.total),
      quoteId: data.quote_id,
    });
    setAppliedCoupon(data.coupon);
  };

  useEffect(() => {
    let active = true;
    const loadCart = async () => {
      try {
        const key = sessionStorage.getItem(storageKey);
        if (key) {
          try {
            const { data } = await orderService.recoverCheckout(key);
            if (!active) return;
            if (!data?.id || !data.order_number) throw new Error('Missing order identifier');
            sessionStorage.removeItem(storageKey);
            fetchCart();
            refreshCatalog();
            if (data.payment_method === 'cod' && isConfirmed(data)) {
              setCompleted(data);
            } else {
              navigate(data.payment_method === 'cod' ? orderPath(data.order_number) :
                '/payment/return/' + data.order_number, { replace: true });
            }
            return;
          } catch (error) {
            if (error.response?.status !== 404) throw error;
          }
        }
        const response = await cartService.getSummary();
        if (active) updateSummary(response.data.data);
      } catch (error) {
        if (active) setLoadError(paymentMessage(error, 'Unable to load your checkout. Please try again.'));
      } finally {
        if (active) setCartLoaded(true);
      }
    };
    loadCart();
    return () => { active = false; };
  }, [navigate, storageKey, fetchCart]);

  const updateCoupon = async (remove = false) => {
    if (!remove && !couponCode.trim()) {
      setCouponError('Please enter a coupon code');
      return;
    }
    setCouponLoading(true);
    setCouponError('');
    try {
      const response = remove ? await cartService.getSummary() : await cartService.applyCoupon(couponCode);
      updateSummary(response.data.data);
      if (remove) setCouponCode('');
    } catch (error) {
      setCouponError(paymentMessage(error, 'Unable to update your coupon. Please try again.'));
    } finally {
      setCouponLoading(false);
    }
  };

  if (completed) return <OrderConfirmation order={completed} />;

  if (!cartLoaded || isLoading) {
    return (
      <div className="min-h-screen bg-gray-50 py-12">
        <div className="container-custom">
          <div className="animate-pulse">
            <div className="h-8 bg-gray-200 rounded w-1/4 mb-8"></div>
            <div className="h-96 bg-gray-200 rounded"></div>
          </div>
        </div>
      </div>
    );
  }

  if (loadError || savedOrder) {
    return (
      <div className="container-custom py-12 text-center space-y-4">
        <p role="alert">{loadError || 'Your order is saved. You can continue payment from My Orders.'}</p>
        <Link to="/orders" className="btn-primary">My Orders</Link>
        {savedOrder && <Link to={'/payment/return/' + savedOrder.order_number} className="btn-outline">
          Check payment
        </Link>}
        {!savedOrder && <button className="btn-outline" onClick={() => window.location.reload()}>Retry</button>}
        {!savedOrder && <Link className="btn-outline" to="/cart">Review cart</Link>}
      </div>
    );
  }

  if (cartItems.length === 0) {
    return (
      <div className="min-h-screen bg-gray-50 py-12">
        <div className="container-custom text-center">
          <h1 className="text-3xl font-display font-bold mb-4">Cart is Empty</h1>
          <p className="text-gray-600 mb-8">Please add items to your cart before checkout</p>
          <Link to="/shop" className="btn-primary">
            Continue Shopping
          </Link>
          <Link to="/orders" className="btn-outline ml-2">My Orders</Link>
        </div>
      </div>
    );
  }

  const handleSubmit = async (event) => {
    event.preventDefault();
    if (submission.current || couponLoading) return;
    submission.current = true;
    setLoading(true);
    setConfirmation('');
    let order;
    try {
      const key = sessionStorage.getItem(storageKey) || crypto.randomUUID();
      sessionStorage.setItem(storageKey, key);
      const payload = {
        checkout_key: key,
        quote_id: pricing.quoteId,
        expected_total: pricing.total.toFixed(2),
        payment_method: paymentMethod,
        customer_email: formData.email.trim(),
        shipping_name: formData.first_name.trim() + ' ' + formData.last_name.trim(),
        shipping_address: formData.address.trim() + ', ' + formData.state.trim() + ' ' + formData.postal_code.trim(),
        shipping_city: formData.city.trim(),
        shipping_phone: formData.phone.trim(),
        notes: formData.notes,
        coupon_code: appliedCoupon?.code || '',
      };
      try {
        const result = await orderService.create(payload);
        if (!result.data?.id || !result.data.order_number) throw new Error('Missing order identifier');
        order = result.data;
      } catch (error) {
        // The order may have committed before the response was lost.
        if (error.response && error.response.status < 500) throw error;
        const { data } = await orderService.recoverCheckout(key);
        if (!data?.id || !data.order_number) throw new Error('Missing order identifier');
        order = data;
      }
      sessionStorage.removeItem(storageKey);
      refreshCatalog();
      if (order.payment_method === 'cod') {
        if (isConfirmed(order)) setCompleted(order);
        else navigate(orderPath(order.order_number), { replace: true });
        fetchCart();
        return;
      }
      if (order.payment_method === 'raast') {
        navigate('/payment/return/' + order.order_number, { replace: true });
        fetchCart();
        return;
      }
      fetchCart();
      await redirectToSafepay(order.order_number);
    } catch (error) {
      if (order) {
        setSavedOrder(order);
        setLoadError('We could not open Safepay. Your order is saved. Check its status to retry.');
      } else if (error.response?.data?.summary) {
        sessionStorage.removeItem(storageKey);
        updateSummary(error.response.data.summary);
        setConfirmation('Your cart or price changed. Review the new total and confirm again.');
      } else if (error.response?.status === 409) {
        setLoadError('Check My Orders before submitting another order.');
      } else {
        toast.error(paymentMessage(error, 'Unable to confirm the order. Check My Orders or try again.'));
      }
    } finally {
      submission.current = false;
      setLoading(false);
    }
  };

  // Calculate original total (before product discounts)
  const originalSubtotal = cartItems.reduce((sum, item) => {
    const originalPrice = parseFloat(item.original_price || item.product_price) || 0;
    return sum + (originalPrice * item.quantity);
  }, 0);
  
  // Product discount savings
  const productDiscount = originalSubtotal - pricing.subtotal;

  return (
    <div className="min-h-screen bg-gray-50 py-12">
      <div className="container-custom">
        <h1 className="text-3xl font-display font-bold mb-8">Checkout</h1>

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-8">
          {/* Checkout Form */}
          <div className="lg:col-span-2">
            <form onSubmit={handleSubmit} aria-busy={loading} className="space-y-6">
              {/* Personal Information */}
              <div className="card p-6">
                <h2 className="text-xl font-semibold mb-4">Personal Information</h2>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                  <div>
                    <label htmlFor="checkout-first_name" className="label">First Name</label>
                    <input
                      type="text"
                      className="input"
                      required
                      maxLength={49}
                      disabled={loading}
                      id="checkout-first_name"
                      value={formData.first_name}
                      onChange={(e) => setFormData({ ...formData, first_name: e.target.value })}
                    />
                  </div>
                  <div>
                    <label htmlFor="checkout-last_name" className="label">Last Name</label>
                    <input
                      type="text"
                      className="input"
                      required
                      maxLength={50}
                      disabled={loading}
                      id="checkout-last_name"
                      value={formData.last_name}
                      onChange={(e) => setFormData({ ...formData, last_name: e.target.value })}
                    />
                  </div>
                  <div>
                    <label htmlFor="checkout-email" className="label">Email</label>
                    <input
                      type="email"
                      className="input"
                      required
                      maxLength={254}
                      disabled={loading}
                      id="checkout-email"
                      value={formData.email}
                      onChange={(e) => setFormData({ ...formData, email: e.target.value })}
                    />
                  </div>
                  <div>
                    <label htmlFor="checkout-phone" className="label">Phone</label>
                    <input
                      type="tel"
                      minLength={7}
                      pattern="\+?[0-9][0-9 \(\)\-]{6,19}"
                      className="input"
                      required
                      maxLength={20}
                      disabled={loading}
                      id="checkout-phone"
                      value={formData.phone}
                      onChange={(e) => setFormData({ ...formData, phone: e.target.value })}
                    />
                  </div>
                </div>
              </div>

              {/* Shipping Address */}
              <div className="card p-6">
                <h2 className="text-xl font-semibold mb-4">Shipping Address</h2>
                <div className="space-y-4">
                  <div>
                    <label htmlFor="checkout-address" className="label">Street Address</label>
                    <input
                      type="text"
                      className="input"
                      required
                      maxLength={150}
                      disabled={loading}
                      id="checkout-address"
                      value={formData.address}
                      onChange={(e) => setFormData({ ...formData, address: e.target.value })}
                    />
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                    <div>
                      <label htmlFor="checkout-city" className="label">City</label>
                      <input
                        type="text"
                        className="input"
                        required
                        maxLength={100}
                      disabled={loading}
                      id="checkout-city"
                      value={formData.city}
                        onChange={(e) => setFormData({ ...formData, city: e.target.value })}
                      />
                    </div>
                    <div>
                      <label htmlFor="checkout-state" className="label">State</label>
                      <input
                        type="text"
                        className="input"
                        required
                        maxLength={75}
                      disabled={loading}
                      id="checkout-state"
                      value={formData.state}
                        onChange={(e) => setFormData({ ...formData, state: e.target.value })}
                      />
                    </div>
                    <div>
                      <label htmlFor="checkout-postal_code" className="label">Postal Code</label>
                      <input
                        type="text"
                        className="input"
                        required
                        maxLength={20}
                      disabled={loading}
                      id="checkout-postal_code"
                      value={formData.postal_code}
                        onChange={(e) => setFormData({ ...formData, postal_code: e.target.value })}
                      />
                    </div>
                  </div>
                </div>
              </div>

              {/* Payment Method */}
              <div className="card p-6">
                <h2 className="text-xl font-semibold mb-4">Payment Method</h2>
                <div className="space-y-3">
                  <label className="flex items-center p-4 border rounded-lg cursor-pointer hover:bg-gray-50">
                    <input
                      type="radio"
                      name="payment"
                      value="cod"
                      disabled={loading}
                      checked={paymentMethod === 'cod'}
                      onChange={(e) => setPaymentMethod(e.target.value)}
                      className="mr-3"
                    />
                    <div>
                      <p className="font-medium">Cash on Delivery</p>
                      <p className="text-sm text-gray-600">Pay when you receive</p>
                    </div>
                  </label>

                  {methods?.card && (
                    <label className="flex items-center p-4 border rounded-lg cursor-pointer hover:bg-gray-50">
                      <input
                        type="radio"
                        name="payment"
                        value="safepay"
                        checked={paymentMethod === 'safepay'}
                        onChange={(e) => setPaymentMethod(e.target.value)}
                        className="mr-3"
                        disabled={loading}
                      />
                      <div>
                        <p className="font-medium">Debit/Credit Card</p>
                        <p className="text-sm text-gray-600">Powered by Safepay</p>
                      </div>
                    </label>
                  )}
                  {methods?.raast && (
                    <label className="flex items-center p-4 border rounded-lg cursor-pointer hover:bg-gray-50">
                      <input type="radio" name="payment" value="raast" className="mr-3"
                        checked={paymentMethod === 'raast'} disabled={loading}
                        onChange={event => setPaymentMethod(event.target.value)} />
                      <span>Raast - JazzCash, Easypaisa and Bank Apps</span>
                    </label>
                  )}
                  {!methods && <p role="status">Checking online payment availability...</p>}
                  {methods && !methods.card && !methods.raast && (
                    <p className="text-sm text-gray-600">Online payment is currently unavailable.</p>
                  )}
                </div>
              </div>

              {/* Order Notes */}
              <div className="card p-6">
                <h2 className="text-xl font-semibold mb-4">Order Notes (Optional)</h2>
                <textarea
                  className="input min-h-[100px]"
                  placeholder="Any special instructions for your order..."
                  maxLength={500}
                  disabled={loading}
                  aria-label="Order notes"
                  value={formData.notes}
                  onChange={(e) => setFormData({ ...formData, notes: e.target.value })}
                />
              </div>

              {confirmation && <p role="alert" className="text-amber-800">{confirmation}</p>}
              <button type="submit" className="btn-primary w-full py-4 text-lg" disabled={loading || couponLoading}>
                <span aria-live="polite">{loading ? 'Processing your order…' :
                  (paymentMethod === 'cod' ? 'Place Order' : 'Continue to Safepay') + ' · Rs. ' + pricing.total.toFixed(2)}</span>
              </button>
            </form>
          </div>

          {/* Order Summary */}
          <div className="lg:col-span-1">
            <div className="card p-6 sticky top-24">
              <h2 className="text-xl font-semibold mb-4">Order Summary</h2>

              {/* Cart Items */}
              <div className="space-y-4 mb-6">
                {cartItems.map((item) => (
                  <div key={item.id} className="flex gap-3">
                    <OrderImage src={item.product_image} alt={item.product_name} className="w-16 h-16 rounded" />
                    <div className="flex-1">
                      <p className="font-medium text-sm">{item.product_name}</p>
                      <p className="text-gray-500 text-sm">Qty: {item.quantity}</p>
                      <div className="flex items-center gap-2">
                        <span className="text-primary font-semibold text-sm">
                          Rs. {parseFloat(item.product_price || 0).toFixed(2)}
                        </span>
                        {item.is_on_sale && item.original_price && (
                          <span className="text-gray-400 text-xs line-through">
                            Rs. {parseFloat(item.original_price).toFixed(2)}
                          </span>
                        )}
                      </div>
                    </div>
                    <div className="text-right">
                      <span className="font-semibold text-sm">
                        Rs. {Number(item.subtotal).toFixed(2)}
                      </span>
                    </div>
                  </div>
                ))}
              </div>

              {/* Coupon Code */}
              <div className="border-t pt-4 mb-4">
                <label className="label text-sm font-medium mb-2">Promo Code</label>
                {appliedCoupon ? (
                  <div className="flex items-center justify-between bg-green-50 border border-green-200 rounded-lg p-3">
                    <div>
                      <span className="font-medium text-green-700">{appliedCoupon.code}</span>
                      <p className="text-sm text-green-600">
                        {appliedCoupon.discount_type === 'percentage' 
                          ? `${appliedCoupon.discount_value}% off`
                          : appliedCoupon.discount_type === 'free_shipping'
                          ? 'Free Shipping'
                          : `Rs. ${appliedCoupon.discount_value} off`
                        }
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => updateCoupon(true)}
                      disabled={loading || couponLoading}
                      className="text-red-500 hover:text-red-700 text-sm font-medium"
                    >
                      Remove
                    </button>
                  </div>
                ) : (
                  <div className="flex gap-2">
                    <input
                      type="text"
                      className="input flex-1"
                      placeholder="Enter coupon code"
                      value={couponCode}
                      maxLength={50}
                      disabled={loading || couponLoading}
                      onChange={(e) => {
                        setCouponCode(e.target.value.toUpperCase());
                        setCouponError('');
                      }}
                    />
                    <button
                      type="button"
                      onClick={() => updateCoupon()}
                      disabled={loading || couponLoading}
                      className="btn-secondary px-4"
                    >
                      {couponLoading ? '...' : 'Apply'}
                    </button>
                  </div>
                )}
                {couponError && (
                  <p className="text-red-500 text-sm mt-1">{couponError}</p>
                )}
              </div>

              {/* Price Breakdown */}
              <div className="border-t pt-4 space-y-3">
                {/* Original Price (if there's product discount) */}
                {productDiscount > 0 && (
                  <div className="flex justify-between text-gray-500">
                    <span>Original Price</span>
                    <span className="line-through">Rs. {originalSubtotal.toFixed(2)}</span>
                  </div>
                )}

                {/* Product Discount */}
                {productDiscount > 0 && (
                  <div className="flex justify-between text-green-600">
                    <span>Product Discount</span>
                    <span>-Rs. {productDiscount.toFixed(2)}</span>
                  </div>
                )}

                {/* Subtotal */}
                <div className="flex justify-between text-gray-600">
                  <span>Subtotal</span>
                  <span>Rs. {pricing.subtotal.toFixed(2)}</span>
                </div>

                {/* Coupon Discount */}
                {pricing.discount > 0 && (
                  <div className="flex justify-between text-green-600">
                    <span>Coupon Discount</span>
                    <span>-Rs. {pricing.discount.toFixed(2)}</span>
                  </div>
                )}

                {/* Shipping */}
                <div className="flex justify-between text-gray-600">
                  <span>Shipping</span>
                  {pricing.shipping === 0 ? (
                    <span className="text-green-600 font-medium">Free</span>
                  ) : (
                    <span>Rs. {pricing.shipping.toFixed(2)}</span>
                  )}
                </div>

                {/* Free shipping notice */}
                {pricing.shipping > 0 && pricing.subtotal < pricing.freeShippingThreshold && (
                  <p className="text-xs text-gray-500">
                    Add Rs. {(pricing.freeShippingThreshold - pricing.subtotal).toFixed(2)} more for free shipping
                  </p>
                )}

                {/* Total */}
                <div className="border-t pt-3 flex justify-between font-bold text-lg">
                  <span>Total</span>
                  <span className="text-primary">Rs. {pricing.total.toFixed(2)}</span>
                </div>

                {/* Total Savings */}
                {(productDiscount + pricing.discount) > 0 && (
                  <div className="bg-green-50 rounded-lg p-3 text-center">
                    <span className="text-green-700 font-medium">
                      🎉 You're saving Rs. {(productDiscount + pricing.discount).toFixed(2)}!
                    </span>
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};

export default Checkout;

