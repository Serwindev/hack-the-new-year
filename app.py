import hashlib
import hmac
import json
import os
from datetime import datetime
from html import escape

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse

load_dotenv()
APP_SLUG = os.environ["APP_SLUG"]
WEBHOOK_SECRET = os.environ["WEBHOOK_SECRET"]

app = FastAPI()
events = []  # newest first; cleared when the server restarts

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="4">
<title>Issue Intelligence: connection test</title>
<style>
:root{color-scheme:light dark;--bg:#f3f6fb;--ink:#14213d;--soft:#55617a;--line:#cbd4e6;--go:#1f4fd8}
@media(prefers-color-scheme:dark){:root{--bg:#0f1729;--ink:#e8edf8;--soft:#9aa7c2;--line:#2b3856;--go:#3b6cf0}}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 system-ui,sans-serif}
main{max-width:640px;margin:auto;padding:48px 20px}
h1{font-size:2rem;line-height:1.15;margin:0 0 8px}
p,small{color:var(--soft)}
.btn{display:inline-block;background:var(--go);color:#fff;padding:12px 18px;border-radius:6px;text-decoration:none;font-weight:600}
ul{list-style:none;padding:0;margin-top:40px;border-left:2px solid var(--line)}
li{padding:0 0 24px 18px;overflow-wrap:anywhere}
a{color:inherit}
</style></head><body><main>
<h1>Is GitHub talking to us?</h1>
<p>Install the app on a repository, then open an issue there. It appears below within a few seconds.</p>
<a class="btn" href="https://github.com/apps/__SLUG__/installations/new" target="_blank" rel="noopener">Install GitHub App</a>
<ul>__ITEMS__</ul>
</main></body></html>"""


def add(title, detail, url=""):
    events.insert(0, (datetime.now().strftime("%H:%M:%S"), title, detail, url))
    del events[50:]


@app.get("/", response_class=HTMLResponse)
def home():
    items = ""
    for time, title, detail, url in events:
        heading = escape(title)
        if url:
            heading = f'<a href="{escape(url)}" target="_blank" rel="noopener">{heading}</a>'
        items += f"<li><strong>{heading}</strong><br>{escape(detail)}<br><small>{time}</small></li>"
    if not items:
        items = "<li>Nothing received yet.</li>"
    return PAGE.replace("__SLUG__", escape(APP_SLUG)).replace("__ITEMS__", items)


@app.post("/webhook")
async def webhook(request: Request):
    body = await request.body()
    expected = "sha256=" + hmac.new(WEBHOOK_SECRET.encode(), body, hashlib.sha256).hexdigest()
    received = request.headers.get("X-Hub-Signature-256", "")
    if not hmac.compare_digest(expected.encode(), received.encode()):
        print("Rejected: signature mismatch. Check WEBHOOK_SECRET.")
        raise HTTPException(401, "Bad signature")

    event = request.headers.get("X-GitHub-Event", "")
    data = json.loads(body)
    action = data.get("action", "")

    if event == "issues":
        issue = data["issue"]
        repo = data["repository"]["full_name"]
        add(f"#{issue['number']} {issue['title']}",
            f"Issue {action} in {repo}. {(issue.get('body') or '')[:200]}",
            issue["html_url"])
    elif event in ("installation", "installation_repositories"):
        add("App installation updated", f"{event}: {action}")
    elif event == "ping":
        add("Webhook connected", "GitHub sent a test ping.")

    print(f"Received {event} {action}")
    return {"ok": True}