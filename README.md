# Zest Driver API

Flask API for the Zest Driver web application and admin dashboard.

## Configure

Create a local environment file from the template:

```bash
cp .env.example .env
```

Set unique `SECRET_KEY` and `JWT_SECRET_KEY` values before deployment. Configure `DATABASE_URL` and any optional integrations in this backend `.env`; do not place private credentials in the frontend. The environment template contains development-only values and empty optional integration credentials.

Parcel quote signing is disabled while the default development `SECRET_KEY` is in use. Set a high-entropy secret before enabling production bookings.

For interactive maps and Places search, set `GOOGLE_MAPS_BROWSER_API_KEY` to a Google Maps JavaScript API key restricted to the deployed site referrer and the Maps JavaScript API (including Places API (New) for address suggestions). Parcel quotes use `GOOGLE_MAPS_SERVER_API_KEY` (or the legacy server-side `GOOGLE_MAPS_API_KEY`) for Routes API `ComputeRoutes`. The public `/api/v1/maps/config` endpoint returns only the browser-restricted key; it never returns either server-side key. Keep the two keys separate and enable billing and the corresponding Maps APIs in Google Cloud.

## Parcel delivery

Customer accounts register through `/api/v1/auth/register` with `"role": "customer"`. Authenticated customers request a signed, ten-minute driving quote from `POST /api/v1/customer/route-quotes`, create an order through `POST /api/v1/customer/orders`, and read their order history/tracking through `/api/v1/customer/orders` and `/api/v1/customer/track/<order_reference>`. The backend calculates KSh 100 per driving mile from Routes API road distance and verifies the signed quote. The customer's proposed amount is stored separately from the calculated amount and is never treated as agreed until an operator accepts it or both parties accept the counteroffer.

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
