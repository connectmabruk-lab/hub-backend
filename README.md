# Zest Driver API

Flask API for the Zest Driver web application and admin dashboard.

## Configure

Create a local environment file from the template:

```bash
cp .env.example .env
```

Set unique `SECRET_KEY` and `JWT_SECRET_KEY` values before deployment. Configure `DATABASE_URL` and any optional integrations in this backend `.env`; do not place private credentials in the frontend. The environment template contains development-only values and empty optional integration credentials.

Parcel quote signing is disabled while the default development `SECRET_KEY` is in use. Set a high-entropy secret before enabling production bookings.

For the interactive map and human-readable address suggestions, set `GOOGLE_MAPS_BROWSER_API_KEY` in the backend environment to a browser key restricted to `https://drivershub26.netlify.app/*`. Enable Maps JavaScript API and Places API (New) for that key. The browser receives this restricted key from `/api/v1/maps/config`; no Google key is required in Netlify's build environment.

Set `GOOGLE_MAPS_SERVER_API_KEY` in the backend environment for Places API (New) place verification and Routes API `ComputeRoutes`. The legacy `GOOGLE_MAPS_API_KEY` is accepted as a server-key fallback. Keep the server key restricted to those server APIs and never return it to the browser. Enable billing for both keys' Google Cloud projects. The public `/api/v1/integrations/status` response reports whether the running backend sees its server key; `/api/v1/maps/config` reports whether a browser key is available.

## Parcel delivery

Customer accounts register through `/api/v1/auth/register` with `"role": "customer"`. The frontend uses Places Autocomplete (New) for readable suggestions, then sends selected Place IDs to `POST /api/v1/customer/route-quotes`. The backend resolves both IDs with Places API (New), calculates a signed ten-minute driving quote with Routes API, and stores the verified addresses and coordinates from the signed quote when `POST /api/v1/customer/orders` is submitted. Client-supplied coordinates are not used for routing or persisted as authoritative location data. Customers read order history/tracking through `/api/v1/customer/orders` and `/api/v1/customer/track/<order_reference>`. The backend calculates KSh 100 per driving mile from road distance; a proposed amount remains separate until it is agreed.

Operators with `trips:read` can review parcel bookings and their persistent negotiation history through `GET /api/v1/admin/parcels`. Operators with `trips:write` use `POST /api/v1/admin/parcels/<id>/negotiations` to accept, reject, or counteroffer. Customers respond through `POST /api/v1/customer/orders/<id>/negotiations`. Only mutually agreed prices enter the driver queue.

Approved online drivers poll `GET /api/v1/trips/available`, claim confirmed requests with `POST /api/v1/trips/<id>/accept`, and advance a parcel through pickup and delivery using `PATCH /api/v1/trips/<id>/status`. Optional customer parcel photos upload through `POST /api/v1/uploads/parcel-photo` and require Cloudinary credentials. Apply the additive schema change before deploying:

```bash
flask --app run db upgrade
```

For a single-instance Render Free service without a pre-deploy command or shell, set the service's Start Command to `./start.sh`. It applies pending migrations before starting Gunicorn. Use a pre-deploy command or a one-off migration job instead when running multiple instances.

Customer tracking polls the existing trip record every 15 seconds; driver phone numbers and live GPS positions are not exposed by the customer tracking API.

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
