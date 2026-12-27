# FlairCharmz Google sign-in and registration

## Release status

The local implementation is ready for staging. Google Identity Services returned HTTP 403 with an origin authorization error for both `http://localhost:3000` and `https://flaircharmz.com`. The production-origin check served the local build through browser interception and sent the button request to Google. The current public storefront served HTTP 200 and referenced `https://charme-website.onrender.com`. The local frontend and backend client IDs match. Verify the OAuth client and its origins in Google Cloud before enabling the button publicly.

No production deployment, live payment, or production migration was performed. The Django tests used a temporary SQLite database. The backend still uses the existing Neon configuration on Render.

## Customer experience

The storefront uses rose gold `#B76E79`, blush `#F8E8E8`, champagne `#F7E7CE`, ivory `#FFFEF9`, and gold `#D4A574`. Login and registration reuse the storefront's Playfair Display headings, Quicksand body text, Lora italic caption, rounded inputs and pill buttons. Darker rose controls improve contrast. The desktop card adds a small original pearl and heart bracelet. On phones the illustration disappears so the fields take priority.

The official Google button loads only on authentication pages. Customers can still use existing email credentials, reveal passwords with the keyboard, reset a password and return to their intended page. A signed-in customer returning from the configurator can resume saving the design. The in-memory configurator selections survive in-app navigation. A full browser reload clears unsaved selections.

[Desktop login](docs/phase3/desktop.png) ? [Mobile registration](docs/phase3/mobile.png)

## Authentication contract

Both endpoints accept JSON POSTs from allowed browser origins with the `X-FlairCharmz-Auth: google` header. The frontend also sends the existing guest cart identifier. The private API middleware returns `Cache-Control: private, no-store`.

- `/api/v1/auth/google/nonce/` returns a signed, origin-bound challenge valid for ten minutes. Only the hash of a consumed challenge is stored. A database uniqueness constraint prevents reuse across workers.
- `/api/v1/auth/google/` accepts the Google ID token in `credential`. Django uses google-auth to verify the signature, issuer, audience, expiry, subject, verified email and nonce. The server uses the verified subject as the stable Google identity.
- A new customer receives an ordinary account with an unusable password. Returning customers receive the existing application JWTs. The browser stores the same FlairCharmz session tokens as password login. Google credentials stay in memory for the exchange.
- An existing email match returns HTTP 409 and `link_required`. To connect the account the customer enters the current FlairCharmz password and selects the same Google account again. The backend checks the password against the matching account with a fresh Google token. Existing passwords, IDs, orders, payments and designs stay attached to that customer.
- Staff, superusers, inactive accounts, ambiguous email matches and conflicting Google identities are rejected. The Google endpoints use a dedicated per-process throttle of 30 requests per minute per client address. Browser origin validation and the custom JSON header protect the credential exchange. Existing CSRF middleware and secure production cookies stay enabled.
- The existing transactional cart merge combines product quantities and retains authenticated custom pieces. Checkout independently verifies current pricing, availability and inventory. The authentication path never charges or reserves stock.

## Tests and performance

Django system checks, migration consistency and the Vite production build passed. The 42 Django tests include eight account tests and 34 existing regressions. The Google verifier is mocked in the account suite. Tests cover registration, repeat login, linking with valid and invalid passwords, duplicate accounts, rejected claims, replay, expired challenges, origin checks, account restrictions, cart quantities, design and payment records, order history, JWT refresh, logout and password reset.

Existing regression tests cover COD, Safepay card and Raast flows, webhooks, recovery, pricing, inventory and catalog caching. The gateway tests use simulated responses. No live Google identity or real payment was verified.

Chrome checked widths of 320, 360, 390, 768 and 1024 pixels, keyboard password visibility, reduced motion, a simulated 1.5-second API delay and the retry hint after an unsuccessful Google attempt. A real Google account chooser could not open. The password form returned to checkout with a simulated API response after the unsuccessful Google attempt. The loading delay was simulated locally and does not measure Render startup time.

The shared authentication chunk measured about 2.65 KB gzip for JavaScript and 1.04 KB gzip for CSS, plus a 2.21 KB SVG before compression. The Google script is fetched separately only when needed. The build still reports the existing large configurator chunk and outdated Browserslist data.

## Google Cloud configuration

1. Open [Google Auth Platform](https://console.cloud.google.com/auth/clients) in the project that owns the configured OAuth client. Under Branding, set the app name to FlairCharmz, select the support and developer contact emails, and use the verified domain `flaircharmz.com`. Enter the real published homepage, privacy and terms URLs where required.
2. Under Audience, choose External for public customers. During testing, add the intended test accounts. Complete any required brand verification and publish the OAuth app before opening it to customers. Basic sign-in uses identity claims only.
3. Under Clients, select the matching **Web application** client. Add these exact entries under Authorized JavaScript origins, one per line. Use no paths or trailing slashes.

   - `https://flaircharmz.com`
   - `http://localhost`
   - `http://localhost:3000`

   Add other origins only when actually used, such as a verified staging hostname. The popup flow does not require an authorized redirect URI. The API host is not the browser origin. No Google client secret is needed.
4. Save and allow changes to propagate. Restart Vite if the client ID changed. Use a clean browser session to check the button, then test a new account, returning sign-in, cancellation and password-confirmed linking. If Google still returns 403, confirm that the browser build uses the exact Web application client from this project and that the actual address bar origin is listed.

[Google client setup](https://developers.google.com/identity/gsi/web/guides/get-google-api-clientid) ? [Google ID token verification](https://developers.google.com/identity/gsi/web/guides/verify-google-id-token) ? [Google button API](https://developers.google.com/identity/gsi/web/reference/js-reference)

## Manual deployment after approval

1. Validate on staging first. In the backend directory install `python -m pip install -r requirements.txt`. Run `python manage.py check` and `python manage.py test apps.accounts apps.orders apps.payments apps.customization apps.products --noinput` against an isolated test database. In the frontend directory run `npm ci` and `npm run build`.
2. On Render confirm `DJANGO_SETTINGS_MODULE=config.settings.production`, the existing strong `DJANGO_SECRET_KEY`, the existing Neon `DATABASE_URL` and `ALLOWED_HOSTS` including `charme-website.onrender.com`. Set `GOOGLE_CLIENT_ID` to the Web application ID. Include `https://flaircharmz.com` in `CORS_ALLOWED_ORIGINS` and `CSRF_TRUSTED_ORIGINS`, retaining legitimate existing origins and the admin host. Set `FRONTEND_URL=https://flaircharmz.com`. Keep existing payment settings.
3. Confirm the Neon backup and review `python manage.py migrate accounts 0003 --plan` on the intended release environment. Apply `python manage.py migrate accounts 0003 --noinput` once through the release process if it is not already handled by the configured migration command. The additive migration creates only the Google identity and used nonce tables. Do not reverse it to roll back the application.
4. Deploy the backend first. Verify a trusted-origin CORS preflight allows the custom header and that both auth endpoints return private, no-store responses. Verify password login before enabling Google.
5. On Cloudflare Pages set `VITE_API_URL=https://charme-website.onrender.com/api/v1` and `VITE_GOOGLE_CLIENT_ID` to the same public client ID. Build with `npm run build` and publish `dist`. Verify the served headers from `frontend/public/_headers` including `Cross-Origin-Opener-Policy: same-origin-allow-popups` and the Google script, frame and style sources. The CSP leaves API connections unrestricted by connect-src so existing storefront services continue to work. Check the actual response on SPA routes.
6. Verify a signed-in test customer can reach checkout, see saved designs and order history, and sign out. Confirm cart quantities are merged once. Check the payment options without placing real orders. If the Google origin check remains blocked, leave `VITE_GOOGLE_CLIENT_ID` empty in the deployed build to hide the Google button.

## Rollback

For a Google-only issue, remove the frontend ID and rebuild, then unset the backend ID to disable the exchange. Password login stays available. Google-only customers can use the existing email-code password reset. For a full rollback, restore the previous frontend and backend releases together, keeping both additive tables and the existing database. Preserve the original Django signing secret and payment configuration.

## Phase 3 files

**Created**

- `backend/apps/accounts/google_login.py`, `backend/apps/accounts/migrations/0003_usedgooglenonce_googleidentity.py`, `backend/apps/accounts/tests.py`
- `frontend/src/components/auth/AuthPage.jsx`, `frontend/src/components/auth/GoogleButton.jsx`, `frontend/src/components/auth/auth.css`
- `frontend/public/charm-bracelet.svg`, `frontend/public/_headers`
- `PHASE3_REPORT.md`, `docs/phase3/desktop.png`, `docs/phase3/mobile.png`

**Modified**

- `backend/apps/accounts/models.py`, `backend/apps/accounts/serializers.py`, `backend/apps/accounts/urls.py`, `backend/apps/accounts/views.py`
- `backend/apps/orders/views.py`, `backend/config/settings/base.py`, `backend/.env.example`, `backend/requirements.txt`
- `frontend/.env.example`, `frontend/vite.config.js`, `frontend/src/App.jsx`, `frontend/src/services/api.js`, `frontend/src/stores/authStore.js`
- `frontend/src/pages/Login.jsx`, `frontend/src/pages/Register.jsx`, `frontend/src/pages/ForgotPassword.jsx`, `frontend/src/pages/Configurator.jsx`
- `frontend/src/components/common/PasswordInput.jsx`, `frontend/src/components/layout/Navbar.jsx`, `frontend/src/components/configurator/SaveDesignModal.jsx`

The backend environment example now uses the setting name DJANGO_SECRET_KEY and empty secret placeholders. The only new application dependency is `google-auth>=2.35,<3`. The frontend uses Google's hosted GIS script directly. Playwright Core was used in a temporary test directory.
