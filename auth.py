"""GitHub sign-in with encrypted cookies shared across serverless instances."""
import base64
import hashlib
import json
import os
import secrets
import threading
import time
from urllib.parse import urlencode

import httpx
from cryptography.fernet import Fernet, InvalidToken
from dotenv import load_dotenv
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse

import bot

load_dotenv()
CLIENT_ID = os.getenv("CLIENT_ID", "")
CLIENT_SECRET = os.getenv("CLIENT_SECRET", "")
BASE_URL = os.getenv("BASE_URL", "http://localhost:8000").rstrip("/")
SECURE = BASE_URL.startswith("https")
MAX_AGE = 8 * 3600
router = APIRouter()
# This cache only reduces GitHub API calls. It is never required to sign in.
repo_cache = {}
cache_lock = threading.Lock()


def cookie_cipher():
    secret = os.getenv("SESSION_SECRET") or CLIENT_SECRET
    if not secret:
        raise HTTPException(500, "Configure SESSION_SECRET for sign-in.")
    key = base64.urlsafe_b64encode(hashlib.sha256(("theophorous-session-v1:" + secret).encode()).digest())
    return Fernet(key)


@router.get("/login")
def login():
    if not (CLIENT_ID and CLIENT_SECRET):
        raise HTTPException(500, "Set CLIENT_ID and CLIENT_SECRET in .env")
    state = secrets.token_urlsafe(24)
    query = urlencode({"client_id": CLIENT_ID, "state": state, "redirect_uri": BASE_URL + "/auth/callback",
                       "prompt": "select_account"})
    response = RedirectResponse("https://github.com/login/oauth/authorize?" + query)
    response.set_cookie("oauth_state", state, max_age=600, httponly=True, samesite="lax", secure=SECURE)
    return response


@router.get("/auth/callback")
def callback(request: Request, code: str = "", state: str = ""):
    expected = request.cookies.get("oauth_state", "")
    if not code or not expected or not secrets.compare_digest(state.encode(), expected.encode()):
        return RedirectResponse("/login")
    r = httpx.post("https://github.com/login/oauth/access_token", timeout=30,
                   headers={"Accept": "application/json"},
                   data={"client_id": CLIENT_ID, "client_secret": CLIENT_SECRET, "code": code})
    r.raise_for_status()
    data = r.json()
    token = data.get("access_token")
    if not token:
        raise HTTPException(401, "GitHub sign-in failed. Check CLIENT_SECRET.")
    login_name = bot.github("GET", "/user", token)["login"]
    age = min(MAX_AGE, int(data.get("expires_in") or MAX_AGE))
    session = {"token": token, "login": login_name, "expires": time.time() + age}
    cookie = cookie_cipher().encrypt(json.dumps(session).encode()).decode()
    response = RedirectResponse("/")
    response.set_cookie("session", cookie, max_age=age, httponly=True, samesite="lax", secure=SECURE)
    response.delete_cookie("oauth_state")
    return response


@router.post("/logout")
def logout(request: Request):
    response = RedirectResponse("/", status_code=303)
    response.delete_cookie("session", httponly=True, samesite="lax", secure=SECURE)
    return response


def user_repos(token):
    """Installed repositories this GitHub user can access."""
    names = []
    for inst in bot.github("GET", "/user/installations?per_page=100", token)["installations"]:
        data = bot.github("GET", f"/user/installations/{inst['id']}/repositories?per_page=100", token)
        names += [r["full_name"] for r in data["repositories"]]
    return sorted(names)


def current(request: Request, refresh: bool = False):
    cookie = request.cookies.get("session", "")
    if not cookie:
        return None
    try:
        session = json.loads(cookie_cipher().decrypt(cookie.encode(), ttl=MAX_AGE))
        if session["expires"] <= time.time():
            return None
    except (InvalidToken, ValueError, KeyError, TypeError):
        return None
    token = session["token"]
    cache_key = hashlib.sha256(token.encode()).hexdigest()
    with cache_lock:
        cached = repo_cache.get(cache_key)
    if not refresh and cached and cached[0] > time.time():
        repos = cached[1]
    else:
        try:
            repos = user_repos(token)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 401:
                return None
            raise HTTPException(503, "GitHub is temporarily unavailable. Please retry.") from exc
        except httpx.HTTPError as exc:
            raise HTTPException(503, "GitHub is temporarily unavailable. Please retry.") from exc
        with cache_lock:
            if len(repo_cache) >= 1000:
                repo_cache.clear()
            repo_cache[cache_key] = (time.time() + 60, repos)
    return {**session, "repos": repos}


def require(request: Request):
    session = current(request)
    if not session:
        raise HTTPException(401, "Sign in first")
    return session
