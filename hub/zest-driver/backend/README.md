# Driver's Hub API
Flask API for the Driver's Hub web application and admin dashboard.

## Configure

Create a local environment file from the template:

```bash
cp .env.example .env
```

Set unique `SECRET_KEY` and `JWT_SECRET_KEY` values before deployment. Configure `DATABASE_URL` and any optional integrations in this backend `.env`; do not place private credentials in the frontend. The environment template contains development-only values and empty optional integration credentials.

Set `APP_ENV=production` in production. Startup then fails closed unless both secrets are at least 32 characters, the database is not SQLite, the Google Maps key is configured, all public URLs and allowed origins use HTTPS, and `PRIVATE_DOCUMENTS_DIR` points to an explicitly configured persistent private volume. The API stores driver identity documents outside static/public directories with owner-only file permissions. Mount durable storage at that path; container-local storage is not durable. Run `flask --app run db upgrade` before deploying the new release.

Delivery and account notifications are stored in the database and synchronized by authenticated polling. FCM is optional; this release does not claim WebSocket or push delivery.

Set a single server-only `GOOGLE_MAPS_API_KEY` for Places API (New), Routes API, and Geocoding API. Never return the key to the frontend. Restrict it by API in Google Cloud; add an IP restriction only if the hosting service has stable outbound IPs. Parcel previews use Leaflet with OpenStreetMap tiles and attribution; Google Routes API provides the encoded route geometry.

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
docker build -t drivers-hub-api .
docker run --env-file .env -p 5000:5000 drivers-hub-api
```

For production, set `APP_ENV=production`, configure the required secrets and service URLs, and mount a persistent private volume at the configured `PRIVATE_DOCUMENTS_DIR`. Do not expose that volume through the web server.

Run database migrations against the configured database before starting the API container. Place the frontend and API behind a shared network or configure the frontend's `/api` proxy to reach this service.

## Tests

```bash
pytest
```

Password recovery currently returns `503 not_configured`; configure and implement a mail delivery and reset-token workflow before advertising account recovery as available.
