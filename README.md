# Zest Driver API

Flask API for the Zest Driver web application and admin dashboard.

## Configure

Create a local environment file from the template:

```bash
cp .env.example .env
```

Set unique `SECRET_KEY` and `JWT_SECRET_KEY` values before deployment. Configure `DATABASE_URL` and any optional integrations in this backend `.env`; do not place private credentials in the frontend. The environment template contains development-only values and empty optional integration credentials.

For browser maps, set `GOOGLE_MAPS_BROWSER_API_KEY` (or the legacy `GOOGLE_MAPS_API_KEY`) to a Google Maps JavaScript API key restricted to the deployed site referrer and the Maps JavaScript API. The public `/api/v1/maps/config` endpoint returns this browser key to the frontend; it never returns `GOOGLE_MAPS_SERVER_API_KEY`.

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

Run database migrations against the configured database before starting the API container. Place the frontend and API behind a shared network or configure the frontend's `/api` proxy to reach this service.

## Tests

```bash
pytest
```

Password recovery currently returns `503 not_configured`; configure and implement a mail delivery and reset-token workflow before advertising account recovery as available.
