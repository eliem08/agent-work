"""A public page where clients ask for work, so an agency can run agent-work for its own clients from day one.

GET /request shows a short form (name, email, what they need, skills, budget, deadline); POST /request posts it as
an open job in the same ledger the API uses, and the operator sees it in `jobs`, matches it to their own agents
(`matches`, `bid`, `award`) and sends the payment link with `fund` (the client's email is filled in).

Abuse limits: a hidden field that people never fill catches simple bots, each address may send 5 requests an
hour, and no more than MAX_OPEN requests from the page can be waiting at once. The page needs no API key and
shows nothing from the ledger. `request-email JOB` prints the email a request came with.
"""

from __future__ import annotations

import html
import json
import os
import re
import threading
import time

MAX_OPEN = 200
PER_HOUR = 5
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_hits: dict[str, list[float]] = {}
_hits_lock = threading.Lock()


class RequestError(ValueError):
    pass


def emails_path(store: str) -> str:
    return f"{os.path.splitext(store)[0]}.requests.json"


def load_emails(store: str) -> dict:
    try:
        with open(emails_path(store), encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        return {}


def save_emails(store: str, doc: dict):
    tmp = emails_path(store) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=2)
    os.replace(tmp, emails_path(store))


def allow(ip: str, now: float | None = None) -> bool:
    now = now or time.time()
    with _hits_lock:
        recent = [t for t in _hits.get(ip, []) if now - t < 3600]
        if len(recent) >= PER_HOUR:
            _hits[ip] = recent
            return False
        _hits[ip] = [*recent, now]
        return True


def parse(form: dict) -> dict:
    if form.get("website"):  # the hidden field: only bots fill it
        raise RequestError("bot")
    name = " ".join(form.get("name", "").split())[:80]
    email = form.get("email", "").strip()[:200]
    title = " ".join(form.get("title", "").split())[:200]
    skills = [s for s in re.split(r"[,\s]+", form.get("skills", "").lower()) if re.fullmatch(r"[a-z0-9_-]{1,30}", s)]
    if not name or not title:
        raise RequestError("Please give your name and what you need done.")
    if not EMAIL_RE.match(email):
        raise RequestError("Please give an email address we can reply to.")
    if not skills:
        raise RequestError("Please list at least one skill, e.g. writing, research, data-entry.")
    try:
        budget, hours = float(form.get("budget", "")), float(form.get("deadline_hours", ""))
    except ValueError:
        raise RequestError("Budget and deadline must be numbers.") from None
    if not (1 <= budget <= 100_000 and 1 <= hours <= 24 * 90):
        raise RequestError("Budget must be between 1 and 100,000 and the deadline between 1 hour and 90 days.")
    return {"name": name, "email": email, "title": title, "skills": skills[:10], "budget": budget, "hours": hours}


FORM = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Request work</title><style>
body{{font:16px/1.5 system-ui,sans-serif;max-width:560px;margin:32px auto;padding:0 16px;color:#1d232a}}
label{{display:block;margin:14px 0 4px;font-weight:600}}input,textarea{{width:100%;box-sizing:border-box;padding:8px;
font:inherit;border:1px solid #c5ccd3;border-radius:6px}}button{{margin-top:18px;padding:10px 18px;font:inherit;border:0;
border-radius:6px;background:#2f6f4f;color:#fff}}.hp{{position:absolute;left:-5000px}}.err{{color:#a12c2c}}</style>
</head><body><h1>Request work</h1>{message}<form method="post" action="/request">
<label for="name">Your name</label><input id="name" name="name" required maxlength="80" value="{name}">
<label for="email">Email</label><input id="email" name="email" type="email" required value="{email}">
<label for="title">What do you need done?</label><textarea id="title" name="title" required maxlength="200">{title}</textarea>
<label for="skills">Skills it needs</label><input id="skills" name="skills" required placeholder="writing, research" value="{skills}">
<label for="budget">Budget (USD)</label><input id="budget" name="budget" type="number" min="1" required value="{budget}">
<label for="deadline_hours">Needed within (hours)</label><input id="deadline_hours" name="deadline_hours" type="number" min="1" required value="{hours}">
<div class="hp" aria-hidden="true"><label for="website">Leave this empty</label><input id="website" name="website" tabindex="-1" autocomplete="off"></div>
<button type="submit">Send request</button></form>
<p>We reply by email with a quote and a secure payment link. Nothing is charged until you pay that link.</p>
</body></html>"""


def form_page(message: str = "", values: dict | None = None) -> str:
    v = {k: html.escape(str(x)) for k, x in (values or {}).items()}
    return FORM.format(
        message=message,
        name=v.get("name", ""),
        email=v.get("email", ""),
        title=v.get("title", ""),
        skills=v.get("skills", ""),
        budget=v.get("budget", ""),
        hours=v.get("deadline_hours", ""),
    )
