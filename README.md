# Issue Intelligence Dashboard

A FastAPI + SQLite issue triage dashboard for the open-source maintenance challenge.

## Run
1. `pip install -r requirements.txt`
2. Copy `.env.example` to `.env` and fill it in.
3. `python -m uvicorn app:app --port 8000`
4. In another terminal: `npx smee-client -u YOUR_SMEE_URL -t http://localhost:8000/webhook`

## GitHub App settings
Issues: Read and write. Events: Issues, Issue comment. Setup URL: `http://localhost:8000/`.

Without a Nebius key, simple keyword rules find missing details. Sign-in: set the Callback URL to `http://localhost:8000/auth/callback` and add CLIENT_ID and CLIENT_SECRET to `.env`.
