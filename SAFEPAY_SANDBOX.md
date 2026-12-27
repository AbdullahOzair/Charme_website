# FlairCharmz | Safepay Payments 2.0 sandbox

Branch `feature/safepay-sandbox`. The implementation is sandbox-only. The configured storefront and API are local, at `http://localhost:3000` and `http://localhost:8000/api/v1`. A public HTTPS webhook is still required for real notification delivery. The browser return verifies through the reporting API independently of the webhook.

## Checkout and recovery

The previous checkout trusted a submitted bracelet price, used different coupon rules for previews and orders, and committed order lines before checking stock. A separate payment request could fail after the cart had been cleared. The order history then labelled a pending order with no payment as confirmed. The old wallet callbacks also accepted unverified updates.

- The catalog determines all prices. The server checks active product and component IDs, bead and charm counts, bracelet length, charm variants, selected options and aggregate stock. The price uses the existing additive material adjustment. It stores the design configuration, placements, variant colors, ring color, unit prices and inventory quantities on the order line. It ignores client prices. A saved design in a cart or completed order cannot be overwritten through the API. Editing a saved design in the configurator invalidates its saved ID.
- The same Decimal quote calculates shipping and eligible coupons for the preview and checkout. The client submits the displayed total and quote fingerprint. Changes require a fresh confirmation. The checkout UUID and request digest protect retries. An authenticated lookup by UUID recovers a lost response.
- One database transaction locks the customer and cart, checks the catalog and coupon, saves the order and payment, deducts stock, records coupon use and removes only the purchased cart lines. PostgreSQL uses row locks and conditional stock updates. SQLite acquires a write lock first and retries transient database locks. Gateway calls run outside transactions.
- COD creates a pending payment immediately. Staff can record collection through the authenticated verification endpoint. Online payment creates a 30-minute reservation and one initial attempt. Order history keeps the exact order available for retry even if setup fails. Reopening checkout verifies the previous tracker first. A token error reuses the tracker. A cancelled or expired tracker permits a new attempt after stock and coupon revalidation. A failed tracker-creation request never receives a hosted URL. A subsequent customer-initiated retry may create a fresh tracker for that same order.
- A cancellation or expiration releases stock and coupon usage once. Run reconciliation periodically to enforce the expiry policy. The browser cannot authorize a payment. A late charge after release, duplicate successful charge, mismatch, interrupted initialization or disputed payment needs staff review. There is no automatic refund. Review flagged orders before fulfillment.
- The storefront has COD and Safepay options, bounded polling with cleanup, retry links and separate fulfillment and payment labels. The server enforces ownership. The payment administration views are read-only. Legacy EasyPaisa and JazzCash creation and callback routes and new Stripe sessions return HTTP 410. Existing records remain accessible. Stripe webhook handling is restricted to Stripe records.
- Logs and API responses omit merchant secrets, raw gateway responses and customer payment credentials. Only the short-lived hosted URL is returned to the browser. The application saves no card number, CVV, OTP or wallet PIN.

## API and configuration

Use the existing ignored `backend/.env`. The backend loads `SAFEPAY_ENVIRONMENT`, `SAFEPAY_BASE_URL`, `SAFEPAY_CURRENCY`, `SAFEPAY_API_KEY`, `SAFEPAY_SECRET_KEY`, `SAFEPAY_WEBHOOK_SECRET`, `FRONTEND_URL` and `BACKEND_URL`. Set the environment to `sandbox`, the base to `https://sandbox.api.getsafepay.com` and currency to `PKR`. Only trusted origins are accepted. HTTP is allowed for loopback addresses only. Keep all keys in the backend. The tracked frontend environment file is for public options such as `VITE_API_URL`.

| Request | Purpose |
| --- | --- |
| `POST /order/payments/v3/` | Create a payment tracker using the server total in paisa, the merchant API key and metadata with `source=hosted` and `order_id`. |
| `POST /client/passport/v1/token` | Retrieve a short-lived checkout token with no request body or explicit scopes. The official Python SDK describes a one-hour lifetime. |
| `GET /reporter/api/v1/payments/{tracker}` | Verify identity, merchant, environment, order reference, currency, amount and current tracker state. |
| `https://sandbox.api.getsafepay.com/embedded/` | Hosted page with encoded `tracker`, `tbt`, `environment`, `source`, `redirect_url` and `cancel_url`. |

The three API calls use `X-SFPY-MERCHANT-SECRET` and bounded network timeouts without redirects. The initial sandbox response has empty metadata. The reporter supplies the associated order reference. An extra `attempt_id` metadata field produced HTTP 500 in the sandbox, so the internal attempt UUID stays local.

- `POST /api/v1/orders/` accepts the checkout key, quote ID, expected total, shipping details, email, optional coupon and payment method.
- `GET /api/v1/orders/checkout/{checkout_key}/` recovers the current user's order.
- `POST /api/v1/payments/safepay/{order_number}/checkout/` returns a validated hosted URL.
- `GET /api/v1/payments/safepay/{order_number}/status/` checks the order with Safepay.
- `POST /api/v1/payments/safepay/webhook/` accepts a signed Payments 2.0 event. Register **payment.succeeded**, **payment.failed** and **payment.refunded**. The handler verifies `X-SFPY-SIGNATURE` using HMAC-SHA512, the shared secret and constant-time comparison. It supports raw bytes and the official SDK's compact JSON representation. It records unique event IDs and queries the reporter before finalizing the payment.
- `/payment/return/{order_number}` shows the result. Cancellation adds `?cancelled=1`. Both paths consult Django.

Official references

- [Express Checkout](https://safepay-docs.netlify.app/build-your-integration/express-checkout/) and [Python SDK](https://github.com/getsafepay/safepay-python)
- [Money](https://safepay-docs.netlify.app/concepts/money/), [tracker states](https://safepay-docs.netlify.app/concepts/tracker-states/) and [reporting response](https://safepay-docs.netlify.app/concepts/fetch-tracker/)
- [Webhook types](https://safepay-docs.netlify.app/developers/webhooks/webhook-types/) and [signature verification](https://safepay-docs.netlify.app/developers/webhooks/verify-hmac-signatures/)
- [Sandbox test cards](https://safepay-docs.netlify.app/developers/safepay/test-cards/) and [sandbox account](https://safepay-docs.netlify.app/developers/safepay/sandbox-environment/)

## Results and limitations

The baseline Django check and Vite build passed. There were no existing checkout tests. The final Django check, migration drift check and 27 local tests passed. An isolated upgrade preserved a historical JazzCash payment and its order. A clean npm install and Vite production build passed. Vite flagged the existing large bundle. A scan of edited files and built JavaScript found none of the configured Safepay credentials. The tests use mocked gateway responses and cover concurrent submission, cart and design pricing, failure rollback, authorization, gateway timeouts, webhook authentication and duplicate delivery, refund evidence, stale notifications, reservation expiry and late charges.

Actual sandbox browser checks used a temporary in-memory database. The original local database and existing orders were preserved. Each mixed basket contained a Rs. 500 product and a Rs. 500 custom bracelet with Rs. 200 shipping.

| Scenario | Result |
| --- | --- |
| COD | Order placed, payment due, one unit of each item deducted, cart empty. |
| Approved sandbox test, CHR-20261227-8SXTUG | Hosted page displayed Rs. 1,200. Returned to FlairCharmz. Reporter verified TRACKER_ENDED and a charge reference. Django recorded one paid order and one successful payment. The browser showed Payment verified. One unit of each item was deducted, and the cart was empty. |
| Cancel and retry, CHR-20261227-8QJAQK | Returned to the app. Reporter still showed TRACKER_STARTED. Retrying reopened the same tracker with one order and one attempt. |
| Unsuccessful card test, CHR-20261227-ZT6S9X | Safepay returned HTTP 403 and a retry prompt. No charge reference. Tracker remained TRACKER_STARTED and the order stayed unpaid. |
| Browser interruption, CHR-20261227-IAA5U4 | My Orders recovered the order. Reload and bounded verification kept it unpaid. Retry reopened the same tracker. |
| Lost response and repeat submission | An isolated Django session returned HTTP 201 followed by HTTP 200 for the same checkout key. Only one order was saved. |

These references identify temporary test orders in the sandbox, not records in the existing local database. Actual webhook delivery and dashboard inspection remain unverified. No public endpoint or dashboard session was available. The successful browser flow used the authenticated reporter. The test suite exercises signed and delayed webhook cases locally. PostgreSQL concurrency and the staging scheduler still require verification. A failed card attempt can remain pending until Safepay delivers a failure event or reports a terminal state.

## Local and staging setup

Use a separate test database or a verified backup. The tracked local SQLite database already had changes when implementation started. The new migrations have only been applied to isolated test databases. The automated tests and browser checks used isolated databases. Apply the additive migrations to the intended database before running the new application.

```powershell
cd backend
python -m pip install -r requirements.txt
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test apps.payments apps.orders apps.customization --noinput
python manage.py migrate --plan
python manage.py migrate
python manage.py runserver 127.0.0.1:8000
```

In a second terminal

```powershell
cd frontend
npm ci
npm run build
npm run dev
```

The manifest now includes the existing configurator's Three.js, React Three Fiber and Drei versions for clean installs.

For staging, provision a separate PostgreSQL database and two HTTPS origins. Set `DJANGO_SETTINGS_MODULE=config.settings.production`, `DJANGO_SECRET_KEY`, `DATABASE_URL`, `ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS`, `CSRF_TRUSTED_ORIGINS`, `FRONTEND_URL` and `BACKEND_URL` to the staging values. Use `VITE_API_URL=https://<api-host>/api/v1` during the frontend build and serve the SPA fallback for deep links. Apply migrations, run the backend checks, then deploy the matching frontend. The default Compose configuration loads local overrides, so set the settings module explicitly. Schedule `python manage.py reconcile_safepay --limit 40` every five minutes. For an individual order use `python manage.py reconcile_safepay --order <order-number>`.

The sandbox dashboard webhook URL is the public backend origin plus `/api/v1/payments/safepay/webhook/`. No public backend was identified. For temporary testing, use a trusted HTTPS tunnel pointing to a separate local test server with debug disabled. Restrict the tunnel to the webhook path and POST, set its hostname in `ALLOWED_HOSTS` and `BACKEND_URL`, and register that HTTPS URL under Developers ? Endpoints in the sandbox dashboard. Use the endpoint's shared secret in the server environment. Verify delivery in the dashboard and disable the tunnel after testing.

## Verification procedure

1. Sign in, add a product and save a custom bracelet. Add it to the cart and check the server price, quantities and coupon.
2. Place a COD order. Check the pending payment, stock and empty cart.
3. Repeat with Safepay. Compare the total on the hosted page. Use only Safepay's published sandbox test cards. Check the return page and compare the tracker with Payments ? Payments 2.0 in the sandbox dashboard.
4. Repeat with a declined test card, an interrupted browser session and cancellation. Check order history, retry on the existing order and verify the stock count.
5. Confirm that duplicate deliveries and delayed notifications do not create additional orders. Inspect the payment, attempt and event records in Django admin.

## Changes and migrations

The existing one-to-one Payment remains the order's payment summary. PaymentAttempt stores a unique local reference, tracker, charge reference, gateway state, status, initialization and verification timestamps, completion time and failure reason. PaymentEvent stores the unique event ID, type, attempt and receipt timestamp. There is a conditional uniqueness constraint on initialization and an index for reconciliation. Order carries the checkout key and digest, customer email, coupon and discount, reservation deadline and release time. OrderItem carries customization and inventory snapshots. Payment adds completion time and a reconciliation flag. Existing rows have nullable or empty defaults.

Created files

- `backend/apps/orders/checkout.py`, `backend/apps/orders/pricing.py`, `backend/apps/orders/migrations/0003_order_checkout_digest_order_checkout_key_and_more.py`
- `backend/apps/payments/safepay.py`, `backend/apps/payments/safepay_views.py`, `backend/apps/payments/settlement.py`, `backend/apps/payments/tests.py`
- `backend/apps/payments/migrations/0002_paymentattempt_payment_completed_at_and_more.py`, `backend/apps/payments/management/commands/reconcile_safepay.py`
- `frontend/src/pages/PaymentReturn.jsx`, `frontend/src/services/safepay.js`, `SAFEPAY_SANDBOX.md`

Modified files

- `backend/.env.example`, `backend/config/settings/base.py`, `backend/requirements.txt` with the existing requests dependency declared explicitly.
- `backend/apps/customization/cleanup.py`, `backend/apps/customization/serializers.py`, `backend/apps/customization/views.py`
- `backend/apps/orders/admin.py`, `backend/apps/orders/models.py`, `backend/apps/orders/serializers.py`, `backend/apps/orders/urls.py`, `backend/apps/orders/views.py`
- `backend/apps/payments/admin.py`, `backend/apps/payments/models.py`, `backend/apps/payments/urls.py`, `backend/apps/payments/views.py`
- `frontend/package.json`, `frontend/package-lock.json`, `frontend/src/App.jsx`
- `frontend/src/components/configurator/AddToCartButton.jsx`, `frontend/src/components/configurator/SaveDesignModal.jsx`
- `frontend/src/pages/Cart.jsx`, `frontend/src/pages/Checkout.jsx`, `frontend/src/pages/Orders.jsx`, `frontend/src/pages/SavedDesigns.jsx`
- `frontend/src/services/api.js`, `frontend/src/services/designService.js`, `frontend/src/stores/cartStore.js`, `frontend/src/stores/configuratorStore.js`

## Release and rollback

Before a production release, verify actual signed delivery and retries, PostgreSQL concurrency, expiration scheduling, staff reconciliation and monitoring. Confirm the merchant's approved capabilities and use separate production credentials and endpoints only after explicit approval. The current sandbox-only host checks deliberately reject production settings. Production needs a separately reviewed implementation, tests and activation decision.

For rollback, stop new checkouts, preserve a backup, reconcile pending orders and leave the webhook and reconciliation process available until outstanding attempts are resolved. Roll back the frontend and backend together. Keep additive migrations and historical records. Do not reverse migrations containing payment attempts or restore an older database over new orders. Keep unverified legacy callbacks disabled.
