# Bracelet orders and read-only inspection

## Deployment correction

The public storefront and charmewebsite.pages.dev served the same older Orders bundle (Orders-CkjOa31W.js). The live Render host served Django's admin CSS, while /static/orders/inspection.js, /static/orders/inspection.css and /static/orders/viewer/viewer.js returned 404. The public GitHub main branch was at 8c9810bd. The bracelet implementation (59426ca2) and redirect correction (2f8c6aea) were on feature/safepay-sandbox. Check the actual deployment commits in both dashboards. A successful Workers build does not update the Pages deployment.

The Render native Python service can retain the backend root directory. Set its build command to `bash build.sh` and confirm the environment provides Node and npm. This script selects config.settings.production, installs requirements, builds the admin module from ../frontend, verifies the three collected assets and applies migrations. Set DJANGO_SETTINGS_MODULE=config.settings.production on the service for the running application. Preserve the existing start command and production database URL. Do not use the default config.settings, which imports local SQLite settings. Verify durable private media storage before taking orders. With a repository-root build use `bash backend/build.sh` and ensure the start command runs in backend.

Deploy the backend first. Verify that both order migrations are applied and that the three order static files return HTTP 200 on the Render host. Next publish the matching commit on Cloudflare Pages, project charmewebsite, with root frontend, build npm run build and output dist. The production API default is in frontend/.env.production. A dashboard VITE_API_URL takes precedence. Verify the public Orders bundle contains the Custom Design badge and the OrderItems bundle contains Customization details. The Pages site can use its built-in SPA routing without the removed catch-all redirects file.

The existing order shown in the screenshot has 20 dark green crackle beads at Rs. 15 each. The recorded item subtotal is Rs. 300 and the order total is Rs. 440. Legacy rows now derive component totals from stored unit prices and quantities, and required counts from the stored inventory. Only a matching, unmodified, ordered design with an existing preview belonging to the buyer can supply a labeled saved preview. There is no exact 3D replay unless the order contains the original visual snapshot. No historical financial rows are changed.

The correction passed 49 Django tests, a clean npm ci, both builds and an isolated production-settings check. Collectstatic and WhiteNoise served the admin assets and the two migrations applied against an in-memory SQLite database. Production activation requires an approved release. No production environment was modified.

## Findings

The active storefront uses React, Vite, Zustand and the existing React Three Fiber and Drei scene. Django REST Framework serves carts and orders. Checkout uses Decimal arithmetic, a quote digest, a checkout key and an atomic inventory reservation. The configured production database is PostgreSQL. Production media uses Cloudinary when configured. Local development uses filesystem storage.

The old order line retained ordered bead IDs, charm angles, prices and aggregate inventory. It omitted the preview, product image, visual properties and model files. The active Orders page expected a nested product image the API never returned. The admin displayed the two JSON fields directly. The cart queried components separately from the quote and did not show the material adjustment. The configurator rounded the displayed price to whole rupees. The active order dialog reused its list response even after a fulfillment change.

The local read-only SQLite check found three orders and no matching subtotal or total from the reported figures. Rs. 276 + Rs. 200 = Rs. 476 and Rs. 370 + Rs. 200 = Rs. 570. These figures alone cannot identify the order or explain the Rs. 94 difference. Compare the production order number, item quantities, stored prices, discount, shipping, payment amount and timestamps before making any historical correction. No financial history was rewritten.

## Data and API

- Saving a design uses the same server pricing function as checkout. The browser sends a multipart image and JSON selections to `POST /api/v1/customization/save/`. Legacy JSON and bounded base64 uploads remain supported. Names, amounts and asset references come from the server catalog. The customer cannot supply archive keys.
- The saved design and cart retain the sequence separately from aggregate components. Cart edit uses the existing configurator and a new saved copy. `POST /api/v1/cart/custom/` accepts optional `replace_item_id` for an owned custom line. Its quantity stays intact. Existing carts without snapshots are prepared on the first quote.
- Checkout revalidates prices and stock and stores version 2 in the existing `OrderItem.customization` JSON field. The snapshot includes component properties, archived assets, ordered IDs, charm instances and angles, variant images, ring color, size, selected options, per-bracelet quantities, required totals and final prices. The layout identifier refers to the current shared scene's fixed spacing and positioning. The existing order fields retain shipping, coupon, discount and grand total. Tax is not a separate charge in this store.
- The order list, detail, recovery and Safepay status use the stored line amounts and customer-safe customization projection. The order dialog refreshes the detail by order number and updates the matching history entry. Legacy records display available facts and indicate when exact reconstruction is impossible.
- `GET /api/v1/customization/previews/<id>/`, `GET /api/v1/cart/previews/<id>/` and `GET /api/v1/orders/images/<id>/` require the owning customer. Returned image paths are relative to the API base. The admin media route requires an active staff session and order view or change permission. The image endpoints use private, no-store responses. Browser object URLs are temporary display handles and are revoked on unmount.
- The existing customer canvas produces a 512-pixel WebP with PNG fallback. The backend validates format, size, dimensions and animation, then re-encodes the image. A failed capture can be retried or saved without an image. Upload errors return before design creation. Preview storage does not participate in checkout, inventory updates or payment retries.
- Private media is content-addressed. Production uses authenticated Cloudinary raw objects when configured. Local storage defaults to `backend/private-media` outside public media. Each archived file is independent of the catalog. New order previews reuse the saved bytes. No cleanup of ordered assets runs when the source design expires or is deleted.
- The admin page shows the numbered arrangement, component table, required inventory, charm gaps and stored prices. Only the inspection button imports the separate module. The existing JewelryViewer and BraceletScene use the purchased inputs, demand rendering, OrbitControls, disabled editing, no try-on and no save actions. Closing unmounts the canvas and disposes viewer-owned textures and loaded private models. The preview and sequence are available when loading fails.

## Verification

Django checks, migration consistency, the storefront build and the separate admin build passed. The initial implementation passed 48 tests using an isolated SQLite database, including 42 existing tests and six order tests. The new tests cover repeated sequences with equal counts, multiple designs, charms, multiple quantities, a mixed cart, price and asset changes, source deletion, cart replacement, pre-migration carts, permissions, failed uploads, replay, status parity and legacy orders. The paginated history used three queries for six orders. Existing payment tests simulate Safepay and Raast, including retries, webhooks, stock and COD.

Chrome checks used synthetic order data and a local build. The viewer was requested once across four opens and zero times before the first click. Desktop and phone-width checks passed for rotation, zoom, Escape, unmounting and the WebGL-disabled fallback. External requests were blocked, so the existing studio HDR fallback used the built-in lights. The customer order page displayed the image and expandable breakdown. The real configurator captured a 512 x 512 WebP and submitted a 3,666-byte multipart payload for three beads.

| Measurement | Before | After |
| --- | ---: | ---: |
| Storefront entry JS, local build | 331,746 bytes | 331,872 bytes |
| First order list render, local mock run | 280 ms | 300 ms |
| API calls up to list rendering | 2 | 2 |
| Admin viewer download before clicking | 0 | 0 |
| Admin viewer on first click, gzip | - | 502.33 KB |

The timings are single local observations, not production benchmarks. Detail opening adds one refresh and visible protected thumbnails require individual authenticated reads. Chrome JavaScript heap after garbage collection was 0.61 MB before loading and 7.06, 7.39, 7.83 and 7.99 MB after the four closes. The module remains cached. The short run does not establish a memory plateau or measure GPU memory. The test used software WebGL and did not verify physical mobile hardware.

## Deployment after approval

Run from a clean checkout with the frontend and backend available in the same build workspace. The generated admin module is ignored by Git and must be created before Django collects static assets. If the Render service builds only the backend directory, build the viewer in CI and include the generated module in the backend build artifact.

```powershell
cd frontend
npm ci
npm run build:admin
npm run build
cd ../backend
python -m pip install -r requirements.txt
python manage.py check
python manage.py test apps.accounts apps.orders apps.payments apps.customization apps.products --noinput
python manage.py collectstatic --noinput
python manage.py migrate --plan
```

After reviewing the plan and backing up Neon, run the release migration once on the intended database.

```powershell
python manage.py migrate --noinput
```

The additive migrations are `customization.0002_customdesign_preview_key_customdesign_snapshot` and `orders.0004_cartitem_snapshot_orderitem_image_key`. They add `CustomDesign.preview_key`, `CustomDesign.snapshot`, `CartItem.snapshot` and `OrderItem.image_key`. Existing orders are left intact. Deploy the compatible backend before the storefront. Verify the admin module is served at `/static/orders/viewer/viewer.js` and that the private image endpoints enforce ownership. Keep the existing Render API URL, frontend origin and payment settings.

Before enabling the release, verify Cloudinary authenticated raw upload and readback on staging, or point `ORDER_MEDIA_ROOT` to persistent private storage. Render's ephemeral filesystem is unsuitable for durable order media. No R2 backend was configured in the inspected settings. Check a real catalog design with textures, a charm variant and an embedded GLB, then verify a sandbox order. No production migration or deployment was run.

For rollback retain the new columns and stored assets. Restore the previous frontend and compatible backend together. Reversing the migrations would discard new snapshot references. Preserve the current API and media routes for orders already created on the new version.

## Limitations

Older orders that never captured an image or visual asset cannot be reconstructed reliably from the live catalog. Missing, oversized or externally referenced model files disable exact 3D inspection and leave the recorded sequence available. An uploaded image is validated and tied to its owner, but its visual correspondence to the submitted selections cannot be independently proven by the backend. Production Cloudinary delivery, live payments and the reported production discrepancy remain unverified.

## Changed files

The deployment correction added `backend/build.sh`, `frontend/.env.production` and `backend/apps/orders/legacy.py` and updated the order admin, media, serializers, views, inspection, template, controller, tests and OrderItems component.

- Root and settings - `.gitignore`, `backend/config/settings/base.py`
- `backend/apps/customization/` - `models.py`, `serializers.py`, `views.py`, `urls.py`, `migrations/0002_customdesign_preview_key_customdesign_snapshot.py`
- `backend/apps/orders/` - `admin.py`, `checkout.py`, `inspection.py`, `media.py`, `models.py`, `pricing.py`, `serializers.py`, `snapshots.py`, `tests.py`, `urls.py`, `views.py`, `migrations/0004_cartitem_snapshot_orderitem_image_key.py`, `templates/admin/orders/item.html`, `static/orders/inspection.js`, `static/orders/inspection.css`
- `frontend/` - `package.json`, `vite.admin.config.js`
- `frontend/src/components/` - `OrderImage.jsx`, `OrderItems.jsx`, `configurator/AddToCartButton.jsx`, `configurator/PriceCalculator.jsx`, `configurator/SaveDesignModal.jsx`, `viewer/BeadMesh.jsx`, `viewer/BraceletScene.jsx`, `viewer/CharmMesh.jsx`, `viewer/JewelryViewer.jsx`, `viewer/OrderViewer.jsx`
- `frontend/src/` - `hooks/useCanvasCapture.js`, `pages/Cart.jsx`, `pages/Checkout.jsx`, `pages/Orders.jsx`, `pages/PaymentReturn.jsx`, `pages/SavedDesigns.jsx`, `services/designService.js`
- `BRACELET_ORDERS.md`

No new runtime dependency was installed. The generated viewer is a separate build of the existing rendering engine.
