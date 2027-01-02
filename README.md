# Zest Driver API

Flask API for the Zest Driver web application and admin dashboard.

## Configure

Create a local environment file from the template:

```bash
cp .env.example .env
```

Set unique `SECRET_KEY` and `JWT_SECRET_KEY` values before deployment. Configure `DATABASE_URL` and any optional integrations in this backend `.env`; do not place private credentials in the frontend. The environment template contains development-only values and empty optional integration credentials.

Parcel quote signing is disabled while the default development `SECRET_KEY` is in use. Set a high-entropy secret before enabling production bookings.

Set the single `GOOGLE_MAPS_API_KEY` in the backend environment. Flask uses it only for Places API (New), Routes API, and Geocoding API requests; it is never returned to the frontend. The React app calls authenticated, rate-limited Flask endpoints for place search, route quotes, and current-location lookup. The interactive map uses Leaflet with OpenStreetMap tiles; the browser does not load the Google Maps JavaScript SDK or receive a Google key. Enable billing and the three Google APIs for the key, and restrict the key by API. Add a server IP restriction only if the Render service has stable outbound IPs. OpenStreetMap attribution is shown on the map.

The public `/api/v1/maps/config` and `/api/v1/integrations/status` endpoints report key presence only; neither returns a credential.

## Parcel delivery

Customer accounts register through `/api/v1/auth/register` with `"role": "customer"`. The frontend requests readable Places suggestions through `POST /api/v1/maps/places/autocomplete` and confirms the selected Place ID through `GET /api/v1/maps/places/details/<place_id>`. It sends selected Place IDs to `POST /api/v1/customer/route-quotes`; the backend resolves both IDs again and returns a signed ten-minute route quote, including the Routes API encoded driving geometry. At order submission, the server recalculates the route and rejects a changed distance or price before saving. Client-supplied coordinates are not used for authoritative routing or persisted as authoritative location data. Current-location lookup uses `POST /api/v1/maps/places/reverse`. The interactive Leaflet map decodes the verified route geometry, fits the route and both markers into view, and displays OpenStreetMap tiles. Customers read order history/tracking through `/api/v1/customer/orders` and `/api/v1/customer/track/<order_reference>`. Pricing is KSh 100 per started driving mile: `ceil(actual distance in miles) × 100`. Actual road miles and billable miles are recorded separately; a proposed amount remains separate until it is agreed. Route quotes are stored as customer-owned, single-use records in addition to being signed and are revalidated against the current driving route before an order is saved.

The existing operator-review workflow remains the default for API clients that omit `negotiation_workflow`. The customer web app opts into the additive driver marketplace by sending `"negotiation_workflow": "marketplace"` with an order. Marketplace requests start in `requested`, allow approved drivers to offer or accept the customer's price through `/api/v1/driver/trips/<id>/negotiate` and `/api/v1/driver/trips/<id>/accept-offer`, and let the customer accept, counter, or reject an offer through `/api/v1/customer/orders/<id>/negotiations`. After agreement, the customer publishes the request through `/api/v1/customer/orders/<id>/publish`.

Operators with `trips:read` can review parcel bookings and their persistent operator negotiation history through `GET /api/v1/admin/parcels`. Operators with `trips:write` use `POST /api/v1/admin/parcels/<id>/negotiations` to accept, reject, or counteroffer. Customers respond through `POST /api/v1/customer/orders/<id>/negotiations`. This legacy workflow continues to feed the confirmed-request driver queue.

Approved online drivers poll `GET /api/v1/trips/available` for marketplace requests, and accepted-price requests become published delivery quests at `GET /api/v1/driver/delivery-quests`. A driver claims a published request with `POST /api/v1/driver/delivery-quests/<id>/accept`; the first eligible driver to claim it is assigned. Existing confirmed requests remain available through `POST /api/v1/trips/<id>/accept`. Drivers advance parcels through pickup and delivery using `PATCH /api/v1/trips/<id>/status`. Optional customer parcel photos upload through `POST /api/v1/uploads/parcel-photo` and require Cloudinary credentials.

The root Dockerfile and `.dockerignore` are intended for Render's repository-root context. Apply pending schema changes before serving traffic:

```bash
flask --app run db upgrade
```

Driver onboarding uploads JPEG, PNG, or WebP identity and vehicle images through `POST /api/v1/uploads/driver-document` using the `kind` form field (`passport_photo`, `licence_front`, `licence_back`, or `vehicle_photo`). Submit the details and consent to `POST /api/v1/driver/registration` after the required uploads; `GET /api/v1/driver/verification` reports review status. Driver documents are stored under `instance/private_documents` with owner/admin-only access through `GET /api/v1/uploads/driver-document/<driver_id>/<document_kind>`. Keep this directory on persistent private storage in deployed environments; do not serve it as static content.

Configure Render to deploy this repository's `main` branch with Dockerfile path `./Dockerfile` and Docker context `.`. For a single-instance Render Free service without a pre-deploy command or shell, set the service's Start Command to `./start.sh`. It applies pending migrations before starting Gunicorn. Use a pre-deploy command or a one-off migration job instead when running multiple instances.

While a delivery is active, an approved assigned driver's browser shares GPS updates through `POST /api/v1/driver/trips/<id>/location` (at most once every 20 seconds from the web app; the API is rate-limited to six requests per minute). The API stores only the driver's latest location and calculates remaining road distance, ETA, and route geometry through the server-side Google Routes API. The owning customer can read that live location from the order detail and tracking endpoints; another customer cannot. The customer map marks updates older than 90 seconds as potentially stale. Location records are deleted when the trip is delivered, completed, or cancelled. GPS sharing requires browser location permission and stops when the driver's active trip ends. Driver phone numbers remain private.

## Run locally

```bash
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
flask --app run db upgrade
python run.py
```

The API listens on `http://localhost:5000`; versioned endpoints use `/api/v1`. The development configuration uses SQLite unless `DATABASE_URL` is set.

## Run with Docker

Build the API image and pass the backend environment file at runtime:

```bash
docker build -t zest-driver-api .
docker run --env-file .env -p 5000:5000 zest-driver-api
```

Run `flask --app run db upgrade` against the configured database before starting the API container. Place the frontend and API behind a shared network or configure the frontend's `/api` proxy to reach this service.

## Tests

```bash
pytest
```

Password recovery currently returns `503 not_configured`; configure and implement a mail delivery and reset-token workflow before advertising account recovery as available.
