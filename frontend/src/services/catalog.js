import { QueryClient, keepPreviousData, useQuery } from '@tanstack/react-query';

const api = (import.meta.env.VITE_API_URL || 'http://localhost:8000/api/v1').replace(/\/$/, '');
const cacheAge = 24 * 60 * 60 * 1000;
const cacheKey = (name) => 'flaircharmz:public:v1:' + api + ':' + name;
const assetKeys = ['categories', 'beads', 'chains', 'charms', 'materials', 'colors'];

export const catalogClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 60_000,
      gcTime: 15 * 60_000,
      retry: (count, error) => count < 1 && !error.permanent,
      retryDelay: 1500,
    },
  },
});

function valid(name, data) {
  if (name === 'assets') return assetKeys.every(key => Array.isArray(data?.[key]));
  return Array.isArray(data?.results) && Array.isArray(data.categories) &&
    Number.isInteger(data.count) && Number.isInteger(data.page);
}

function cached(name) {
  try {
    const entry = JSON.parse(localStorage.getItem(cacheKey(name)));
    if (entry && Date.now() - entry.time < cacheAge && valid(name, entry.data)) return entry.data;
  } catch {
    // Storage may be unavailable in a private browsing context.
  }
}

async function read(path, signal) {
  const response = await fetch(path, {
    signal: AbortSignal.any([signal, AbortSignal.timeout(40_000)]),
    credentials: 'omit', redirect: 'error', headers: { Accept: 'application/json' },
  });
  if (!response.ok || !response.headers.get('content-type')?.includes('application/json')) {
    const error = new Error('Catalog unavailable');
    error.permanent = response.status >= 400 && response.status < 500 && response.status !== 429;
    error.status = response.status;
    throw error;
  }
  return response.json();
}

async function catalog(name, path, signal, persist) {
  const data = await read(api + '/catalog/' + path, signal);
  if (!valid(name, data)) throw new Error('Invalid catalog response');
  if (persist) {
    try {
      localStorage.setItem(cacheKey(name), JSON.stringify({ time: Date.now(), data }));
    } catch {
      // A full storage quota must not prevent browsing.
    }
  }
  return data;
}

// Seed only the public first page and configurator data. Never hydrate account,
// checkout, payment, or cart data into this cache.
async function seed(name, key) {
  const previous = cached(name);
  if (previous) {
    catalogClient.setQueryData(key, previous, { updatedAt: 0 });
    return;
  }
  if (!import.meta.env.PROD) return;
  try {
    const snapshot = await read('/catalog-' + name + '.json', new AbortController().signal);
    if (snapshot.api === api && Date.now() - snapshot.time < cacheAge &&
        valid(name, snapshot.data) && !catalogClient.getQueryData(key)) {
      catalogClient.setQueryData(key, snapshot.data, { updatedAt: 0 });
    }
  } catch {
    // A missing or expired build snapshot falls back to the live endpoint.
  }
}

export function productQuery(filters = {}, page = 1) {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) {
    if (value && !(key === 'ordering' && value === '-created_at')) params.set(key, value);
  }
  if (page > 1) params.set('page', page);
  const query = params.toString();
  return {
    queryKey: ['catalog', 'products', query],
    queryFn: ({ signal }) => catalog('products', query ? '?' + query : '', signal, !query),
    placeholderData: keepPreviousData,
  };
}

export const assetsQuery = {
  queryKey: ['catalog', 'assets'],
  queryFn: ({ signal }) => catalog('assets', 'assets/', signal, true),
};

export function useProducts(filters, page, enabled = true) {
  return useQuery({ ...productQuery(filters, page), enabled });
}

export function useProduct(slug) {
  return useQuery({
    queryKey: ['catalog', 'product', slug],
    queryFn: ({ signal }) => read(api + '/catalog/products/' + encodeURIComponent(slug) + '/', signal),
  });
}

export function initializeCatalog() {
  if (location.pathname === '/' || location.pathname === '/shop') {
    seed('products', productQuery().queryKey);
    catalogClient.prefetchQuery(productQuery());
  }
  if (location.pathname === '/configurator' || location.pathname === '/saved-designs') {
    seed('assets', assetsQuery.queryKey);
    catalogClient.prefetchQuery(assetsQuery);
  }
}

export function refreshCatalog() {
  catalogClient.invalidateQueries({ queryKey: ['catalog'], refetchType: 'none' });
}
