/**
 * Axios API Client Configuration
 */
import axios from 'axios';

const API_BASE_URL = import.meta.env.VITE_API_URL || (import.meta.env.DEV ? 'http://localhost:8000/api/v1' : '/api/v1');

// Read a token from localStorage, falling back to the Zustand auth-storage
// so a rehydrated session (where standalone keys were cleared by a prior
// failed refresh) can still authenticate.
const getStoredToken = (key) => {
  const direct = localStorage.getItem(key);
  if (direct) return direct;
  try {
    const zustand = JSON.parse(localStorage.getItem('auth-storage') ?? '{}');
    return key === 'access_token'
      ? zustand?.state?.accessToken ?? null
      : zustand?.state?.refreshToken ?? null;
  } catch {
    return null;
  }
};

// Keep the standalone keys AND the Zustand auth-storage in sync
const syncTokens = (access, refresh) => {
  if (access) localStorage.setItem('access_token', access);
  if (refresh) localStorage.setItem('refresh_token', refresh);
  try {
    const stored = JSON.parse(localStorage.getItem('auth-storage') ?? '{}');
    if (stored?.state) {
      if (access) stored.state.accessToken = access;
      if (refresh) stored.state.refreshToken = refresh;
      localStorage.setItem('auth-storage', JSON.stringify(stored));
    }
  } catch { /* ignore */ }
};

const clearAuthTokens = () => {
  localStorage.removeItem('access_token');
  localStorage.removeItem('refresh_token');
  try {
    const stored = JSON.parse(localStorage.getItem('auth-storage') ?? '{}');
    if (stored?.state) {
      stored.state.accessToken = null;
      stored.state.refreshToken = null;
      stored.state.isAuthenticated = false;
      stored.state.user = null;
      localStorage.setItem('auth-storage', JSON.stringify(stored));
    }
  } catch { /* ignore */ }
};

// Create axios instance
const isSignIn = url => /^\/auth\/(?:google|register|login)\//.test(url);

const api = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    'Content-Type': 'application/json',
  },
  timeout: 30000,
  withCredentials: true, // Send cookies for session-based cart
});

// Stable per-browser guest id so the guest cart works across domains without
// relying on cross-site session cookies (blocked by SameSite/third-party rules).
const getGuestCartId = () => {
  let id = localStorage.getItem('guest_cart_id');
  if (!id) {
    id =
      globalThis.crypto?.randomUUID?.() ??
      `g_${Date.now()}_${Math.random().toString(36).slice(2)}`;
    localStorage.setItem('guest_cart_id', id);
  }
  return id;
};

// Request interceptor - Add auth token + guest cart id
api.interceptors.request.use(
  (config) => {
    if (config.url === '/contact/') return config;
    const token = getStoredToken('access_token');
    if (token && !isSignIn(config.url)) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    config.headers['X-Guest-Cart'] = getGuestCartId();
    return config;
  },
  (error) => Promise.reject(error)
);

// Response interceptor - Handle token refresh
api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error.config;

    // If 401 and not already retried
    if (error.response?.status === 401 && !originalRequest._retry && !isSignIn(originalRequest.url)) {
      originalRequest._retry = true;

      try {
        const refreshToken = getStoredToken('refresh_token');
        if (refreshToken) {
          const response = await axios.post(`${API_BASE_URL}/auth/token/refresh/`, {
            refresh: refreshToken,
          });

          const { access, refresh } = response.data;
          syncTokens(access, refresh);

          // Retry original request
          originalRequest.headers.Authorization = `Bearer ${access}`;
          return api(originalRequest);
        }
      } catch (refreshError) {
        // Refresh failed — clear everything and send to login
        clearAuthTokens();
        window.location.href = '/login';
        return Promise.reject(refreshError);
      }
    }

    return Promise.reject(error);
  }
);

export default api;

// API Service Functions

// Auth
export const authService = {
  googleNonce: (signal) => api.post('/auth/google/nonce/', {}, {
    headers: { 'X-FlairCharmz-Auth': 'google' }, signal, timeout: 75000,
  }),
  google: (data) => api.post('/auth/google/', data, {
    headers: { 'X-FlairCharmz-Auth': 'google' }, timeout: 75000,
  }),
  register: (data) => api.post('/auth/register/', data),
  login: (data) => api.post('/auth/login/', data),
  logout: (refreshToken) => api.post('/auth/logout/', { refresh: refreshToken }),
  getProfile: () => api.get('/auth/profile/'),
  updateProfile: (data) => api.put('/auth/profile/', data),
  changePassword: (data) => api.post('/auth/change-password/', data),
  requestPasswordReset: (data) => api.post('/auth/password-reset/request/', data),
  confirmPasswordReset: (data) => api.post('/auth/password-reset/confirm/', data),
};

// Products
export const productService = {
  getAll: (params) => api.get('/products/', { params }),
  getBySlug: (slug) => api.get(`/products/${slug}/`),
  getFeatured: () => api.get('/products/featured/'),
  getNewArrivals: () => api.get('/products/new_arrivals/'),
  search: (query) => api.get('/products/', { params: { search: query } }),
};

// Categories
export const categoryService = {
  getAll: () => api.get('/products/categories/'),
  getBySlug: (slug) => api.get(`/products/categories/${slug}/`),
  getFeatured: () => api.get('/products/categories/featured/'),
};

// Cart
export const cartService = {
  get: () => api.get('/cart/'),
  add: (data) => api.post('/cart/', data),
  update: (itemId, data) => api.patch(`/cart/items/${itemId}/`, data),
  remove: (itemId) => api.delete(`/cart/items/${itemId}/`),
  clear: () => api.delete('/cart/'),
  getSummary: (couponCode = '') => api.get('/cart/summary/', { params: { coupon: couponCode } }),
  applyCoupon: (code) => api.post('/cart/apply-coupon/', { code }),
};

// Orders
export const orderService = {
  create: (data) => api.post('/orders/', data),
  getAll: (page = 1, filters = {}, signal) => api.get('/orders/', { params: { page, ...filters }, signal }),
  recoverCheckout: (key) => api.get(`/orders/checkout/${key}/`),
  getById: (number, signal) => api.get(`/orders/${encodeURIComponent(number)}/`, { signal }),
  getDesign: (item, signal) => api.get(`/orders/items/${item}/design/`, { signal }),
  cancel: (id) => api.post(`/orders/${id}/cancel/`),
};

// Payments
export const paymentService = {
  capabilities: (signal) => api.get('/payments/safepay/capabilities/', { signal }),
  startRaast: (number, payer) => api.post('/payments/safepay/' + encodeURIComponent(number) + '/raast/', payer),
  startSafepay: (number) =>
    api.post(`/payments/safepay/${encodeURIComponent(number)}/checkout/`),
  safepayStatus: (number, signal) =>
    api.get(`/payments/safepay/${encodeURIComponent(number)}/status/`, { signal }),
  // Stripe
  createStripePayment: (orderId) => api.post('/payments/stripe/', { order_id: orderId }),
  
  // EasyPaisa
  createEasyPaisaPayment: (orderId, phone) => 
    api.post('/payments/easypaisa/', { order_id: orderId, phone }),
  
  // JazzCash
  createJazzCashPayment: (orderId, phone) => 
    api.post('/payments/jazzcash/', { order_id: orderId, phone }),
  
  // Cash on Delivery
  createCODPayment: (orderId, phone, notes) => 
    api.post('/payments/cod/', { order_id: orderId, phone, notes }),
  
  // Status
  getStatus: (paymentId) => api.get(`/payments/${paymentId}/status/`),
};

// Contact
export const contactService = {
  sendMessage: (data) => api.post('/contact/', data, { withCredentials: false }),
};

export {
  api,
  authService as authAPI,
  productService as productsAPI,
  categoryService as categoriesAPI,
  cartService as cartAPI,
  orderService as ordersAPI,
  paymentService as paymentsAPI,
  contactService as contactAPI,
};

