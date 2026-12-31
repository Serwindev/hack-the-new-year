# Theophorous Dashboard

A FastAPI + SQLite GitHub issue-triage dashboard with optional Nebius AI and Tavily research.

## Run locally

1. Create and activate a Python virtual environment.
2. Install dependencies: `pip install -r requirements.txt`.
3. Copy `.env.example` to `.env` and fill in your GitHub App settings.
4. Start the server: `python -m uvicorn app:app --reload --port 8000`.
5. In another terminal, forward GitHub webhooks with Smee: `npx smee-client -u YOUR_SMEE_URL -t http://localhost:8000/webhook`.

## GitHub App settings

Grant Issues read/write permission and subscribe to Issues and Issue comment events. Set the callback URL to `http://localhost:8000/auth/callback`. Add the GitHub App ID, client ID, client secret, private key and webhook secret to `.env`. Set `APP_SLUG` to the GitHub App slug.

## Tavily issue research

1. Add your Tavily API key to the server-side `.env` as `TAVILY_API_KEY=...`.
2. Optionally set `TAVILY_SEARCH_DEPTH=basic` (or `advanced`) and `TAVILY_MAX_RESULTS=5` (1–10).
3. Open an issue in the dashboard and click **Search with Tavily** in its detail panel.

The browser calls the authenticated `/api/issues/{issue_id}/research` endpoint. The API key stays on the server. Search is performed only when the user clicks the button; results are cached in memory for 10 minutes. If no key is configured, the panel explains how to configure it. Tavily results are references, not proof of root cause. Review sources and avoid sharing secrets or private data in issue descriptions.

## Nebius

Set `NEBIUS_API_KEY` in `.env` to enable the AI-based reporter-detail analysis in `bot.py`. Without it, the bot uses its local rule-based fallback.

## Notes

- `.env` and the SQLite database are local secrets/data and should not be committed.
- The dashboard only displays issues from repositories accessible to the signed-in user.
- Similar-looking issues should be reviewed by a maintainer before being treated as duplicates.
