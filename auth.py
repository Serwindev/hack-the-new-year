"""Sign in with GitHub. Sessions live in memory, so a restart signs everyone out."""
import os
import secrets
import time
from urllib.parse import urlencode

import httpx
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
sessions = {}


@router.get("/login")
def login():
    if not (CLIENT_ID and CLIENT_SECRET):
        raise HTTPException(500, "Set CLIENT_ID and CLIENT_SECRET in .env")
    state = secrets.token_urlsafe(24)
    query = urlencode({"client_id": CLIENT_ID, "state": state, "redirect_uri": BASE_URL + "/auth/callback"})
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
    token = r.json().get("access_token")
    if not token:
        raise HTTPException(401, "GitHub sign-in failed. Check CLIENT_SECRET.")
    sid = secrets.token_urlsafe(32)
    sessions[sid] = {"token": token, "login": bot.github("GET", "/user", token)["login"],
                     "repos": [], "checked": 0, "expires": time.time() + MAX_AGE}
    response = RedirectResponse("/")
    response.set_cookie("session", sid, max_age=MAX_AGE, httponly=True, samesite="lax", secure=SECURE)
    response.delete_cookie("oauth_state")
    return response


@router.post("/logout")
def logout(request: Request):
    sessions.pop(request.cookies.get("session", ""), None)
    response = RedirectResponse("/", status_code=303)
    response.delete_cookie("session")
    return response


def user_repos(token):
    """Installed repositories that this GitHub user can access (first 100 per installation)."""
    names = []
    for inst in bot.github("GET", "/user/installations?per_page=100", token)["installations"]:
        data = bot.github("GET", f"/user/installations/{inst['id']}/repositories?per_page=100", token)
        names += [r["full_name"] for r in data["repositories"]]
    return sorted(names)


def current(request: Request):
    """The signed-in session, or None. Access is re-checked with GitHub as it goes stale."""
    sid = request.cookies.get("session", "")
    s = sessions.get(sid)
    if not s or s["expires"] < time.time():
        sessions.pop(sid, None)
        return None
    if time.time() - s["checked"] > (60 if s["repos"] else 5):
        try:
            s["repos"], s["checked"] = user_repos(s["token"]), time.time()
        except httpx.HTTPError:
            sessions.pop(sid, None)
            return None
    return s


def require(request: Request):
    s = current(request)
    if not s:
        raise HTTPException(401, "Sign in first")
    return s
