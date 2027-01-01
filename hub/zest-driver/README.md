# Driver's Hub

Full-stack driver application with a React driver frontend, React admin dashboard, Python Flask REST API, and PostgreSQL database.

## Structure

```
drivers-hub/
  backend/      Flask API + SQLAlchemy models + migrations
  frontend/     React + Vite + TypeScript + Tailwind driver app + admin dashboard
```

## Prerequisites

- Node.js 18+ and npm
- Python 3.11+
- PostgreSQL (or use SQLite fallback via `DATABASE_URL`)

## Backend setup

```bash
cd drivers-hub/backend
cp .env.example .env   # edit credentials as needed
pip install -r requirements.txt
flask db init          # once, if migrations folder is empty
flask db migrate -m "init"
flask db upgrade
python run.py          # or: gunicorn wsgi:app
```

Backend runs on `http://localhost:5000`. API base: `/api/v1`.

### First administrator

Create the first admin user through the API or a one-time seed. The `users.role` field supports: `super_admin`, `operations_admin`, `support_admin`, `finance_admin`, `read_only_admin`. Driver accounts default to `role: driver`.

```bash
# Example: create a super admin via the API after registering a normal user
curl -X POST http://localhost:5000/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email":"admin@drivershub.local","password":"admin123","full_name":"Admin User"}'
# Then set role=super_admin in the database, or add a CLI seed command.
```

## Frontend setup

```bash
cd drivers-hub/frontend
npm install
npm run dev          # http://localhost:5173
```

Set `VITE_API_BASE_URL` to point at your backend (defaults to `/api`, proxied to localhost:5000 in dev).

## Credentials

- All private credentials live in `backend/.env` (gitignored).
- Commit only `backend/.env.example`.
- Never put secrets in the frontend.

## Optional integrations

- Google Maps: set the backend-only `GOOGLE_MAPS_API_KEY` for Places, Routes, and Geocoding. Parcel road routes are drawn over interactive OpenStreetMap tiles; never set a Google key in the browser.
- Cloudinary: set `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET`.
- Email: set `RESEND_API_KEY` and `MAIL_FROM`.
- Push: set `FCM_PROJECT_ID`, `FCM_CLIENT_EMAIL`, `FCM_PRIVATE_KEY`.

Check `/api/v1/integrations/status` for configuration state (no secrets revealed).

## Parcel delivery workflow

Customer route quotes are calculated server-side from Google Maps driving routes. Quotes expire after 15 minutes and can be used once; proposed prices and all driver/customer counteroffers must stay within 10% of the calculated fare. If Google Maps or pricing configuration is unavailable, the API returns an error instead of estimating a route or price.

Drivers can browse capacity-compatible parcel requests before approval, but contact details and handoff instructions stay hidden and offers/acceptance require an approved, online driver. A driver may accept the customer's price or counteroffer; neither assigns the delivery. The customer must explicitly confirm a driver before the API assigns the trip. Admin parcel monitoring is read-only and refreshes automatically.

## Docker

```bash
docker-compose up --build
```

## Tests

```bash
cd drivers-hub/backend && pytest
cd drivers-hub/frontend && npm test
```
