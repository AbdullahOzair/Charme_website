# FlairCharmz Phase 2

Phase 1 checkpoint `0ffa714a` on `feature/safepay-sandbox`. No production deployment, database migration, Redis addition or plan change. All local application tests used isolated SQLite databases. The sandbox checks created uncharged trackers only.

## Payment availability

The original integration requests CYBERSOURCE for hosted Visa and Mastercard payments. The first sandbox check returned CYBERSOURCE, MPGS and PAYFAST true and RAAST false. Both the card and Raast tracker calls returned those flags. After the credentials changed, both trackers and the passport endpoint returned HTTP 401. The sandbox reported a missing merchant secret. The current capability set is unknown. The old account response does not establish the new account's capabilities.

The checkout verifies online availability with an authenticated server-side capability check, cached for ten minutes per credential pair. On a cache miss the server creates an uncharged sandbox capability tracker. The response to React contains booleans only. An unavailable method is hidden and an unavailable online checkout is rejected before stock or cart changes. COD stays available. The existing hosted card flow uses its original tracker and verification path. The Raast integration uses a separate embedded checkout because the original hosted experience only showed cards and the Raast guide documents an embedded flow.

Raast requires both `SAFEPAY_RAAST_ENABLED=true` and a positive capability check. It reuses the existing payment and attempt models, inventory holds, recovery, idempotency, signed callbacks and reporter verification. The server uses the same key set, a RAAST tracker and a short-lived bearer token. It requests a 15-minute Dynamic QR, renders the supplied payload and shows the provider expiry. The alternative RTP accepts an IBAN or registered mobile number. Payer identifiers are transient. Switching from QR uses the documented action override. The previous QR can remain payable until expiry. The UI locks an active RTP and a locally expired RTP requires status confirmation before another request. Leaving checkout stops browser polling. Cancellation of an individual rail request requires provider evidence. The browser never marks an order paid from an initiation response. An ambiguous initiation is flagged for review.

The sandbox tests cover mocked QR, RTP, rejection, expiry, blocked credentials and duplicate payment notifications. Real QR and RTP initiation and settlement remain blocked. The earlier Phase 1 approved, declined and cancelled card tests used the former credentials. Current online payment tests could not proceed beyond authentication. No banking application was used.

## Activation sequence

1. Keep the current production onboarding application pending until SafePay approves it. Ask SafePay to provision Raast for the sandbox merchant and separately for the production merchant. Use the merchant support channel and the account ID, without sharing keys.
2. In the **sandbox** dashboard, verify that the public API key and private API secret are from the same sandbox account. Update the matching backend variables and the webhook secret from the sandbox endpoint. Restart Django. No extra bank credentials are required by the documented flow.
3. Check `GET /api/v1/payments/safepay/capabilities/` while signed in. Enable the Raast flag only after confirmation from SafePay. Verify the Raast tracker returns RAAST true. Use only sandbox simulations for Dynamic QR, RTP, rejection, expiry and replay. Verify order and inventory consistency.
4. Register a public HTTPS staging webhook at `/api/v1/payments/safepay/webhook/` for payment.succeeded, payment.failed and payment.refunded. Verify real deliveries, reconciliation and retries. Schedule the existing reconciliation command and verify reservation expiry.
5. After approval, confirm live capability flags and obtain the production merchant credentials and webhook secret. A separate reviewed release must add explicit live host and environment selection, including the production reporter and checkout URLs. The current code intentionally rejects live settings. Enable only after production prerequisites, separate authorization and a controlled release.

Official references

- [Raast overview](https://safepay-docs.netlify.app/build-your-integration/raast/overview/) and [API reference](https://apidocs.getsafepay.com/)
- [Dynamic QR](https://safepay-docs.netlify.app/build-your-integration/raast/dynamic-qr/) and [Request to Pay](https://safepay-docs.netlify.app/build-your-integration/raast/request-to-pay/)
- [Status mapping](https://safepay-docs.netlify.app/concepts/raast/payment-statuses/) and [wallet FAQ](https://safepay-docs.netlify.app/faq/raast/)
- [Sandbox keys](https://safepay-docs.netlify.app/developers/safepay/api-keys/)

## Performance measurements

Local Windows Python 3.13, Django 4.2.30, Chrome and Vite production builds. The benchmark used an in-memory copy of the local SQLite catalog with two active products and three charms. Times below are individual runs, with warm medians over five requests. They are not Render or Neon timings.

| Measure | Before | After |
| --- | ---: | ---: |
| WSGI initialization | 1,243 ms | 1,030 ms |
| SQLite connection | 0.76 ms | 0.56 ms |
| First request after process startup | 783 ms products | 561 ms health |
| Warm product API | 7.71 ms, 2 queries | 0.81 ms, 0 queries |
| Product payload | 2,122 bytes | 3,124 bytes including categories, about 970 bytes gzip |
| Charm endpoint | 4 queries | 2 queries |
| Configurator catalog | 6 requests, 9 queries | 1 request, 7 queries on miss, 0 on hit |
| Configurator payload | 11,456 bytes | 11,473 bytes, about 1,731 bytes gzip |
| Initial JS | 1,612 KB, 459 KB gzip | 331 KB, 104 KB gzip |
| Shop first cards | 1,259 ms | 557 ms |
| Shop reload | 543 ms | 198 ms |

The new endpoint's first cache miss after URL loading took 22.73 ms for products and 39.02 ms for assets. Health used zero SQL queries and took 0.3 ms warm. Product and charm serialization medians were about 2.3 and 2.1 ms. SQLite query timing rounded to zero at Django's reporting precision. The local browser observed four product requests across Shop and Home before and one after. A first optimization run took 1,499 ms before prefetching, so browser timing varies. A browser test with the live catalog blocked and a sample static snapshot displayed the product on first visit and reload. This verifies fallback behavior, not deployed snapshot generation.

Six local product images total 21,100,693 bytes. In-memory WebP conversion at 768 ? 1024 and quality 88 produced 663,860 bytes. This is a simulation, not a production transfer measurement. Local image timings varied from 53 to 268 ms and cross-origin transfer sizes were unavailable. Responsive Cloudinary transforms select an appropriate size and format for supported versioned upload URLs. Local files and unsupported URLs retain their originals. Zoom uses the original. The 3D configurator remains a separate 1.22 MB chunk. Vite still warns about this chunk.

## Deployment and verification

- New anonymous GET endpoints are `/api/v1/catalog/`, `/api/v1/catalog/products/{slug}/` and `/api/v1/catalog/assets/`. They exclude inactive records, use gzip and a bounded 60-second in-process cache. Admin edits and committed stock changes invalidate the local revision. Browser and shared caches have short freshness windows. Private API responses use private, no-store. TanStack Query caches public reads for 60 seconds, retains unused data for 15 minutes and retries once. It prefetches the next page and preserves prior data while loading. Only the public first page and jewelry data persist for up to 24 hours.
- On Cloudflare Pages, set `VITE_API_URL` to the actual HTTPS API base including `/api/v1`. Deploy the backend first when approved. The frontend build attempts to generate two static JSON snapshots. Verify their presence in dist. They expire after 24 hours and require a fresh build to renew. A failed snapshot fetch falls back to live requests. A returning browser can use its recent public data. Checkout still validates all prices and availability in Django.
- Render start command in the Procfile uses one worker, four threads and a 90-second timeout. Set `DJANGO_SETTINGS_MODULE=config.settings.production`, `DJANGO_SECRET_KEY`, `ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS`, `FRONTEND_URL`, `BACKEND_URL` and the existing payment variables. Keep the existing `DATABASE_URL` for Neon. For pooled hosts server-side cursors are disabled. Connection health checks are enabled, the default connection lifetime is 60 seconds via `DB_CONN_MAX_AGE` and connect timeout defaults to ten seconds. An optional `DATABASE_DIRECT_URL` provides a direct alias for maintenance. Verify Render and Neon regions and use the same region where possible.
- Monitoring path is `/health/`. Local URL is http://127.0.0.1:8000/health/. The production URL is the actual Render origin plus that path. The repository's example hostname does not establish the actual deployment. Render logs, live host, Neon configuration, storage and production cold-start timings were unavailable. Verify Cloudinary credentials and product media URLs in production. The existing settings use local disk if Cloudinary is absent. The R2 example in the deployment notes is not an active storage backend.
- Render Free can sleep after 15 minutes and take about a minute to restart. That can delay signed webhooks. Always-on hosting is preferable for time-sensitive production payments. A static storefront cannot keep a payment backend available. Confirm delivery retries and periodic reconciliation before accepting live payments.

References for [Render Free](https://render.com/docs/free), [Neon pooling](https://neon.com/docs/connect/connection-pooling), [Neon connection latency](https://neon.com/docs/connect/connection-latency) and [TanStack Query defaults](https://tanstack.com/query/latest/docs/framework/react/guides/important-defaults).

## Verification commands

```powershell
python -B backend/manage.py check
python -B backend/manage.py makemigrations --check --dry-run
python -B backend/manage.py test apps.payments apps.orders apps.customization apps.products --noinput
npm.cmd --prefix frontend run build
```

The 27 existing payment and checkout tests, three additional payment tests and four catalog tests passed. The production build and Django checks passed. No new schema changes are required.

## Changed files

- `PHASE2_REPORT.md`
- `backend/.env.example`
- `backend/Procfile`
- `backend/apps/accessories/views.py`
- `backend/apps/orders/checkout.py`
- `backend/apps/orders/serializers.py`
- `backend/apps/orders/views.py`
- `backend/apps/payments/raast.py`
- `backend/apps/payments/safepay.py`
- `backend/apps/payments/safepay_views.py`
- `backend/apps/payments/settlement.py`
- `backend/apps/payments/tests.py`
- `backend/apps/payments/urls.py`
- `backend/apps/products/catalog.py`
- `backend/apps/products/serializers.py`
- `backend/apps/products/tests.py`
- `backend/apps/products/views.py`
- `backend/config/settings/base.py`
- `backend/config/settings/development.py`
- `backend/config/settings/local.py`
- `backend/config/settings/production.py`
- `backend/config/urls.py`
- `frontend/catalogSnapshot.js`
- `frontend/package-lock.json`
- `frontend/package.json`
- `frontend/src/App.jsx`
- `frontend/src/components/LazyImage.jsx`
- `frontend/src/components/ProductCard.jsx`
- `frontend/src/components/ProductImageGallery.jsx`
- `frontend/src/components/RaastPayment.jsx`
- `frontend/src/components/configurator/BeadPanel.jsx`
- `frontend/src/components/configurator/ChainSelector.jsx`
- `frontend/src/components/configurator/CharmPanel.jsx`
- `frontend/src/components/configurator/ConfiguratorSidebar.jsx`
- `frontend/src/components/layout/Navbar.jsx`
- `frontend/src/hooks/useJewelryAssets.js`
- `frontend/src/main.jsx`
- `frontend/src/pages/Checkout.jsx`
- `frontend/src/pages/Home.jsx`
- `frontend/src/pages/PaymentReturn.jsx`
- `frontend/src/pages/ProductDetail.jsx`
- `frontend/src/pages/Shop.jsx`
- `frontend/src/services/api.js`
- `frontend/src/services/catalog.js`
- `frontend/src/services/productImages.js`
- `frontend/src/services/safepay.js`
- `frontend/src/stores/cartStore.js`
- `frontend/vite.config.js`
