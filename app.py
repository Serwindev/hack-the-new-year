import hashlib
import httpx
import hmac
import json
import os
import re
import sqlite3
import time
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

import auth
import bot
import insight

load_dotenv()
import research
BASE_DIR = Path(__file__).resolve().parent
DB_PATH = Path(os.getenv("DATABASE_PATH", str(BASE_DIR / "issues.db")))
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "")
APP_SLUG = os.getenv("APP_SLUG", "")
APP_INSTALLATION_URL = os.getenv("APP_INSTALLATION_URL", "")
_sync_guard = threading.Lock()
_sync_locks = {}

app = FastAPI(title="Theophorous", version="1.0.0")
class CachedStaticFiles(StaticFiles):
    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        if response.status_code in (200, 304):
            response.headers["Cache-Control"] = "public, max-age=300, stale-while-revalidate=86400"
        return response


app.mount("/static", CachedStaticFiles(directory=BASE_DIR / "static"), name="static")
app.include_router(auth.router)

@contextmanager
def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()

def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def init_db():
    with db() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS issues (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            github_id INTEGER UNIQUE,
            number INTEGER,
            repository TEXT NOT NULL DEFAULT 'demo/sample-project',
            title TEXT NOT NULL,
            body TEXT NOT NULL DEFAULT '',
            url TEXT NOT NULL DEFAULT '',
            state TEXT NOT NULL DEFAULT 'open',
            category TEXT NOT NULL DEFAULT 'Needs triage',
            priority INTEGER NOT NULL DEFAULT 30,
            priority_reason TEXT NOT NULL DEFAULT '',
            recommendation TEXT NOT NULL DEFAULT '',
            missing_info TEXT NOT NULL DEFAULT '',
            estimate_minutes INTEGER NOT NULL DEFAULT 30,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""")
        con.execute("""CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_type TEXT NOT NULL,
            summary TEXT NOT NULL,
            created_at TEXT NOT NULL
        )""")
        count = con.execute("SELECT COUNT(*) FROM issues").fetchone()[0]
        if count == 0:
            samples = [
                (None, 142, "demo/sample-project", "Login fails after latest deployment", "Several users report that sign-in returns an unexpected error after the latest release. No logs attached yet.", "", "open", "Bug", 92, "Authentication is blocked and multiple users are mentioned; impact is not independently verified.", "Check deployment changes around authentication, then request sanitized logs and reproduction steps.", "Sanitized error logs; affected version; steps to reproduce", 120),
                (None, 139, "demo/sample-project", "Add dark mode setting", "It would be useful to let users select a dark theme.", "", "open", "Feature request", 28, "Enhancement request with no reported service failure.", "Review product scope and collect community interest.", "Use case; accessibility requirements", 90),
                (None, 136, "demo/sample-project", "Documentation typo in setup guide", "The installation guide has a typo in the environment variable section.", "", "open", "Documentation", 18, "Small, clearly scoped documentation correction.", "Verify the referenced section and accept a documentation fix.", "Exact page and corrected wording", 15),
                (None, 131, "demo/sample-project", "Application crashes on startup", "The app exits during startup on Python 3.12. It works on Python 3.11.", "", "open", "Bug", 76, "Startup failure is reported with a version difference, but evidence is incomplete.", "Reproduce in a safe isolated environment and compare dependency versions.", "Traceback; OS; dependency lockfile", 75),
            ]
            for row in samples:
                con.execute("""INSERT INTO issues (github_id,number,repository,title,body,url,state,category,priority,priority_reason,recommendation,missing_info,estimate_minutes,created_at,updated_at)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (*row, now(), now()))

def classify(title: str, body: str):
    text = f"{title} {body}".lower()
    if re.search(r"\b(?:crash(?:es|ed|ing)?|errors?|fail(?:s|ed|ure|ing)?|broken|bugs?|exceptions?)\b", text):
        category = "Bug"
    elif re.search(r"\b(?:docs|documentation|typo|readme)\b", text):
        category = "Documentation"
    elif re.search(r"\b(?:features?|add|support|requests?)\b", text):
        category = "Feature request"
    else:
        category = "Needs triage"
    score = 25
    if category == "Bug": score += 25
    if re.search(r"\b(?:crash(?:es|ed|ing)?|cannot|unable|blocked|login|startup)\b", text): score += 20
    if re.search(r"\b(?:all users|multiple users|everyone|production)\b", text): score += 15
    if re.search(r"\b(?:regression|after update|latest deployment)\b", text): score += 10
    score = min(score, 98)
    missing = []
    if not re.search(r"\b(?:steps?|reproduce|how to)\b", text): missing.append("Steps to reproduce")
    if not re.search(r"\b(?:versions?|python 3|v\d+\.)", text): missing.append("Affected version")
    if not re.search(r"\b(?:logs?|traceback|stack trace)\b", text): missing.append("Sanitized logs / traceback")
    estimate = 15 if category == "Documentation" else 90 if score >= 80 else 45 if category == "Bug" else 60
    if category == "Bug":
        recommendation = "Request missing reproduction details, then investigate in an isolated environment. Do not run untrusted code directly."
    elif category == "Feature request":
        recommendation = "Review scope and gather maintainer/community feedback before scheduling."
    elif category == "Documentation":
        recommendation = "Verify the reported section and prepare a focused documentation correction."
    else:
        recommendation = "Ask the reporter for expected behaviour, actual behaviour, environment and reproduction steps."
    reason = "Heuristic triage estimate based on issue wording and reported impact; maintainer verification is required."
    return category, score, reason, recommendation, "; ".join(missing) or "No obvious gaps detected", estimate

@app.on_event("startup")
def startup():
    init_db()
    with db() as con:
        con.execute("DELETE FROM issues WHERE github_id IS NULL")  # old sample rows
        con.execute("CREATE TABLE IF NOT EXISTS repos (name TEXT PRIMARY KEY)")
        con.execute("CREATE TABLE IF NOT EXISTS repo_sync (name TEXT PRIMARY KEY, synced_at REAL NOT NULL)")

def log(kind, text):
    with db() as con:
        con.execute("INSERT INTO events(event_type,summary,created_at) VALUES(?,?,?)", (kind, text, now()))

def save_in(con, issue, repo):
    title, body = issue.get("title", "Untitled"), issue.get("body") or ""
    row = (issue["id"], issue["id"], issue["number"], repo, title, body, issue.get("html_url", ""),
           "closed" if issue.get("state") == "closed" else "open", *classify(title, body), now(), now())
    con.execute("""INSERT OR REPLACE INTO issues(id,github_id,number,repository,title,body,url,state,category,priority,priority_reason,recommendation,missing_info,estimate_minutes,created_at,updated_at)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", row)


def save(issue, repo):
    with db() as con:
        save_in(con, issue, repo)


def sync_user(user, repos=None, force=False):
    """Coalesce simultaneous dashboard requests for the same GitHub user."""
    key = hashlib.sha256(user["token"].encode()).digest()
    with _sync_guard:
        if len(_sync_locks) >= 1024 and key not in _sync_locks:
            _sync_locks.clear()
        lock = _sync_locks.setdefault(key, threading.Lock())
    with lock:
        return _sync_user(user, repos, force)


def _sync_user(user, repos=None, force=False):
    """Refresh only repositories accessible to this user, in bounded parallel requests."""
    names = list(user["repos"] if repos is None else set(repos) & set(user["repos"]))
    if not names:
        return
    with db() as con:
        recent = {r["name"]: r["synced_at"] for r in con.execute("SELECT name, synced_at FROM repo_sync")}
    needed = [name for name in names if force or time.time() - recent.get(name, 0) > 120]
    if not needed:
        return

    def fetch(name):
        return bot.github("GET", f"/repos/{name}/issues?state=open&per_page=100", user["token"], timeout=8)

    results, failures = {}, 0
    with ThreadPoolExecutor(max_workers=min(8, len(needed))) as pool:
        pending = {pool.submit(fetch, name): name for name in needed}
        for future in as_completed(pending):
            try:
                results[pending[future]] = future.result()
            except Exception:
                failures += 1
    if results:
        with db() as con:
            for name, issues in results.items():
                for issue in issues:
                    if "pull_request" not in issue:
                        save_in(con, issue, name)
                con.execute("INSERT OR REPLACE INTO repos(name) VALUES(?)", (name,))
                con.execute("INSERT OR REPLACE INTO repo_sync(name,synced_at) VALUES(?,?)", (name, time.time()))
    if failures and not results:
        raise HTTPException(503, "GitHub could not refresh your repositories. Please retry.")


def sync():
    """Load installed repositories and their open issues from GitHub (first 100 of each)."""
    if not (bot.APP_ID and bot.PRIVATE_KEY):
        return
    found = []
    for inst in bot.github("GET", "/app/installations?per_page=100", bot.app_jwt()):
        token = bot.installation_token(inst["id"])
        for r in bot.github("GET", "/installation/repositories?per_page=100", token)["repositories"]:
            found.append(r["full_name"])
            for i in bot.github("GET", f"/repos/{r['full_name']}/issues?state=open&per_page=100", token):
                if "pull_request" not in i:
                    save(i, r["full_name"])
    with db() as con:
        con.execute("DELETE FROM repos")
        con.executemany("INSERT OR IGNORE INTO repos VALUES(?)", [(n,) for n in found])
        con.execute("DELETE FROM issues WHERE repository NOT IN (SELECT name FROM repos)")

def run_bot(repo, number, installation_id):
    try:
        outcome = bot.handle(repo, number, installation_id)
    except Exception as e:
        outcome = f"Bot failed: {type(e).__name__}: {e}"
    if isinstance(outcome, dict):
        outcome = "Draft available for maintainer review."
    log("bot", f"{repo} #{number}: {outcome}")

def scope(user):
    """SQL condition limiting rows to the user's repositories."""
    return "repository IN (%s)" % ",".join("?" * len(user["repos"])), list(user["repos"])

@app.get("/api/status")
def status(request: Request, refresh: bool = False):
    from fastapi.responses import JSONResponse
    user = auth.current(request, refresh=refresh)
    return JSONResponse({"user": user and user["login"], "repos": user["repos"] if user else [],
                         "slug": APP_SLUG, "installation_url": APP_INSTALLATION_URL, "error": ""},
                        headers={"Cache-Control": "no-store"})

@app.post("/api/sync")
def resync(user=Depends(auth.require)):
    sync_user(user, force=True)
    return {"ok": True}

@app.get("/", response_class=HTMLResponse)
def home():
    return (BASE_DIR / "static" / "index.html").read_text(encoding="utf-8")

@app.get("/api/summary")
def summary(user=Depends(auth.require)):
    sync_user(user)
    where, args = scope(user)
    with db() as con:
        rows = con.execute("SELECT state, priority, estimate_minutes FROM issues WHERE " + where, args).fetchall()
    live = [r for r in rows if r["state"] != "closed"]
    return {"total": len(rows), "priority": sum(r["priority"] >= 70 for r in live),
            "estimated_minutes": sum(r["estimate_minutes"] for r in live), "open": len(live)}

@app.get("/api/issues")
def list_issues(q: str = "", state: str = "all", category: str = "all", sort: str = "priority", repo: str = "all", user=Depends(auth.require)):
    sync_user(user, None if repo == "all" else [repo])
    allowed = {"priority": "priority DESC, updated_at DESC", "newest": "updated_at DESC", "oldest": "updated_at ASC"}
    where, args = scope(user)
    sql = "SELECT * FROM issues WHERE " + where
    if q:
        sql += " AND (title LIKE ? OR body LIKE ? OR repository LIKE ?)"
        args += [f"%{q}%"] * 3
    if state != "all": sql += " AND state=?"; args.append(state)
    if category != "all": sql += " AND category=?"; args.append(category)
    if repo != "all": sql += " AND repository=?"; args.append(repo)
    sql += " ORDER BY " + allowed.get(sort, allowed["priority"])
    with db() as con:
        rows = [dict(r) for r in con.execute(sql, args).fetchall()]
    return [{**r, **insight.brief(r)} for r in apply_priorities(rows)]

@app.get("/api/issues/{issue_id}")
def get_issue(issue_id: int, repo: str = "", number: int = 0, user=Depends(auth.require)):
    row = get_issue_row(issue_id, user, repo, number)
    return {**with_priority(dict(row)), **insight.brief(dict(row)), "ai_available": bool(bot.NEBIUS_KEY and row["body"])}


@app.get("/api/issues/{issue_id}/brief")
def issue_brief(issue_id: int, repo: str = "", number: int = 0, user=Depends(auth.require)):
    """Generate an optional AI brief after the issue has opened."""
    row = get_issue_row(issue_id, user, repo, number)
    brief = insight.brief(dict(row), use_ai=True)
    return {"summary": brief["summary"], "next_step": brief["next_step"], "source": brief["source"]}

@app.get("/api/issues/{issue_id}/research")
def research_issue(issue_id: int, refresh: bool = False, repo: str = "", number: int = 0, user=Depends(auth.require)):
    """Search public technical references for an issue using the server-side Tavily key."""
    row = get_issue_row(issue_id, user, repo, number)
    try:
        return research.search_issue(dict(row), refresh=refresh)
    except Exception as exc:
        # Keep provider details out of the response; avoid leaking request or credential data.
        print(f"Tavily research failed for issue {issue_id}: {type(exc).__name__}")
        raise HTTPException(502, "Tavily research is temporarily unavailable. Please try again.") from exc

@app.post("/api/issues/{issue_id}/ask")
def ask_reporter(issue_id: int, repo: str = "", number: int = 0, user=Depends(auth.require)):
    row = get_issue_row(issue_id, user, repo, number)
    try:
        inst = bot.github("GET", f"/repos/{row['repository']}/installation", bot.app_jwt())["id"]
        outcome = bot.handle(row["repository"], row["number"], inst, preview=True)
        if isinstance(outcome, dict):
            outcome = "Preview generated. Use maintainer controls to review and post."
    except Exception as e:
        outcome = f"Bot failed: {type(e).__name__}: {e}"
    log("bot", f"{row['repository']} #{row['number']}: {outcome}")
    return {"outcome": outcome}

def get_issue_row(issue_id, user, repo="", number=0):
    def find():
        with db() as con:
            return con.execute("SELECT * FROM issues WHERE id=?", (issue_id,)).fetchone()
    row = find()
    if not row and repo and number > 0:
        if repo not in user["repos"]:
            raise HTTPException(404, "Issue not found")
        try:
            issue = bot.github("GET", f"/repos/{repo}/issues/{number}", user["token"], timeout=8)
        except Exception as exc:
            raise HTTPException(503, "Could not load this issue from GitHub. Please retry.") from exc
        if issue.get("id") != issue_id or "pull_request" in issue:
            raise HTTPException(404, "Issue not found")
        save(issue, repo)
        row = find()
    elif not row:
        sync_user(user)
        row = find()
    if not row or row["repository"] not in user["repos"]:
        raise HTTPException(404, "Issue not found")
    return row

@app.post("/webhook")
async def webhook(request: Request, tasks: BackgroundTasks):
    body = await request.body()
    if not WEBHOOK_SECRET:
        raise HTTPException(401, "Set WEBHOOK_SECRET in .env")
    else:
        expected = "sha256=" + hmac.new(WEBHOOK_SECRET.encode(), body, hashlib.sha256).hexdigest()
        received = request.headers.get("X-Hub-Signature-256", "")
        if not hmac.compare_digest(expected, received): raise HTTPException(401, "Bad webhook signature")
    event = request.headers.get("X-GitHub-Event", "")
    try: data = json.loads(body)
    except json.JSONDecodeError: raise HTTPException(400, "Invalid JSON")
    action = data.get("action", "")
    repo = data.get("repository", {}).get("full_name", "")
    if event == "issues":
        save(data["issue"], repo)
        log("github_issue", f"Issue {action}: {repo} #{data['issue']['number']}")
    elif event in ("ping", "installation", "installation_repositories"):
        log(event, f"GitHub event: {event} {action}")
        tasks.add_task(sync)
    human = data.get("sender", {}).get("type") != "Bot"
    reply = event == "issue_comment" and action == "created" and data["sender"]["login"] == data["issue"]["user"]["login"]
    if human and "installation" in data and (reply or (event == "issues" and action in ("opened", "edited", "reopened"))):
        tasks.add_task(run_bot, repo, data["issue"]["number"], data["installation"]["id"])
    return {"ok": True}

@app.get("/api/events")
def recent_events(user=Depends(auth.require)):
    with db() as con:
        rows = [dict(r) for r in con.execute("SELECT * FROM events ORDER BY id DESC LIMIT 200")]
    return [e for e in rows if any(f"{r} #" in e["summary"] for r in user["repos"])][:8]

@app.get("/health")
def health(): return {"ok": True}

# Maintainer controls require a same-origin request with a custom header.
import maintainer


def require_action(request):
    if request.headers.get("X-Theophorous-Action") != "1":
        raise HTTPException(403, "Missing action confirmation header")


def apply_priorities(rows):
    with db() as con:
        con.execute("CREATE TABLE IF NOT EXISTS priority_overrides (issue_id INTEGER PRIMARY KEY, priority INTEGER NOT NULL, reason TEXT NOT NULL)")
        overrides = {r["issue_id"]: r for r in con.execute("SELECT * FROM priority_overrides")}
    return [{**row, "priority": overrides[row["id"]]["priority"], "priority_reason": overrides[row["id"]]["reason"]}
            if row["id"] in overrides else row for row in rows]


def with_priority(row):
    with db() as con:
        con.execute("CREATE TABLE IF NOT EXISTS priority_overrides (issue_id INTEGER PRIMARY KEY, priority INTEGER NOT NULL, reason TEXT NOT NULL)")
        override = con.execute("SELECT priority, reason FROM priority_overrides WHERE issue_id=?", (row["id"],)).fetchone()
    if override:
        return {**row, "priority": override["priority"], "priority_reason": override["reason"]}
    return row


@app.post("/api/issues/{issue_id}/review")
def review_issue(issue_id: int, payload: dict, request: Request, repo: str = "", number: int = 0, user=Depends(auth.require)):
    require_action(request)
    row = dict(get_issue_row(issue_id, user, repo, number))
    action = payload.get("action")
    path = f"/repos/{row['repository']}/issues/{row['number']}"
    try:
        if action in ("suggestions", "priority_explanation", "draft") and not bot.NEBIUS_KEY:
            raise HTTPException(503, "Nebius is not configured. Add NEBIUS_API_KEY to Vercel Production and redeploy.")
        if action == "suggestions":
            return maintainer.suggestions(row["repository"], row, user["token"])
        if action == "priority_explanation":
            return maintainer.priority_explanation(row)
        if action == "draft":
            return maintainer.draft_reply(row)
        if action == "bot_preview":
            if bot.KEY_APP_ID != str(bot.APP_ID):
                raise HTTPException(503, "PRIVATE_KEY_APP_ID must match APP_ID for your new GitHub App key.")
            if not bot.APP_ID or not bot.PRIVATE_KEY:
                raise HTTPException(503, "Bot preview needs APP_ID and PRIVATE_KEY configured for the GitHub App in Vercel.")
            installation = bot.github("GET", f"/repos/{row['repository']}/installation", bot.app_jwt())["id"]
            result = bot.handle(row["repository"], row["number"], installation, preview=True)
            return result if isinstance(result, dict) else {"message": result}
        if action == "labels":
            return {"labels": [x["name"] for x in bot.github("GET", f"/repos/{row['repository']}/labels?per_page=100", user["token"])]}
        if action == "priority":
            score = payload.get("priority")
            if type(score) is not int or not 0 <= score <= 100:
                raise HTTPException(400, "Priority must be between 0 and 100")
            with db() as con:
                con.execute("CREATE TABLE IF NOT EXISTS priority_overrides (issue_id INTEGER PRIMARY KEY, priority INTEGER NOT NULL, reason TEXT NOT NULL)")
                con.execute("INSERT OR REPLACE INTO priority_overrides VALUES (?,?,?)",
                            (issue_id, score, "Priority corrected by a maintainer."))
            return {"message": "Priority saved in the dashboard."}
        if action == "reply":
            body = payload.get("body", "")
            if not isinstance(body, str) or not body.strip() or len(body) > 60000:
                raise HTTPException(400, "Enter a reply of up to 60,000 characters")
            bot.github("POST", path + "/comments", user["token"], json={"body": body})
        elif action == "close":
            bot.github("PATCH", path, user["token"], json={"state": "closed"})
        elif action == "label":
            labels = payload.get("labels")
            if not isinstance(labels, list) or not labels or len(labels) > 20 or not all(isinstance(x, str) and 0 < len(x) <= 100 for x in labels):
                raise HTTPException(400, "Select valid labels")
            bot.github("POST", path + "/labels", user["token"], json={"labels": labels})
        else:
            raise HTTPException(400, "Unknown action")
        log("maintainer", f"{row['repository']} #{row['number']}: {action}")
        return {"message": "GitHub updated."}
    except HTTPException:
        raise
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        if "nebius" in str(exc.request.url).lower():
            message = "Nebius rejected the request. Check NEBIUS_API_KEY and the configured model."
        elif status in (401, 403):
            message = "GitHub denied this action. Check GitHub App permissions and reconnect your account."
        elif status == 404:
            message = "GitHub could not find the issue or app installation. Check the app is installed on this repository."
        else:
            message = "An external service returned an error. Please retry."
        raise HTTPException(502, message) from exc
    except (ValueError, TypeError) as exc:
        raise HTTPException(503, "Check the server's provider configuration in Vercel.") from exc
    except Exception as exc:
        print("Review action failed:", action, type(exc).__name__)
        raise HTTPException(502, "This action is temporarily unavailable. Please retry.") from exc
