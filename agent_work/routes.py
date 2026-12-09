"""Hosted routes: GET and POST /request (clients ask for work, see requests.py) and POST /stripe/funding.

POST /stripe/funding is Stripe's webhook for Checkout payments (see funding.py).

In the Stripe dashboard, send checkout.session.completed, checkout.session.async_payment_succeeded and
checkout.session.expired to https://<PUBLIC_URL>/stripe/funding and set its signing secret as
FUNDING_WEBHOOK_SECRET. Without it the route answers 503 and records nothing.
"""

from __future__ import annotations

import os
import threading
from urllib.parse import parse_qs

from . import requests as reqs
from .funding import Funding, FundingError
from .ops import load, save

STORE_FILE = "agent-work-market.json"  # the same ledger the API's commands use
_lock = threading.Lock()


def funding_webhook(handler, body: bytes):
    secret = os.environ.get("FUNDING_WEBHOOK_SECRET", "")
    if not secret:
        return 503, "text/plain; charset=utf-8", b"set FUNDING_WEBHOOK_SECRET"
    with _lock:
        fb = Funding(str(handler.data_dir / STORE_FILE))
        try:
            what = fb.webhook(body, handler.headers.get("Stripe-Signature", ""), secret)
        except FundingError as e:
            return 400, "text/plain; charset=utf-8", str(e).encode()
        fb.save()
    return 200, "text/plain; charset=utf-8", what.encode()


HTML = "text/html; charset=utf-8"


def request_page(handler):
    return 200, HTML, reqs.form_page().encode("utf-8")


def request_submit(handler, body: bytes):
    if len(body) > 10_000:
        return 413, HTML, b"<p>That request is too long.</p>"
    form = {k: v[0] for k, v in parse_qs(body.decode("utf-8", "replace")).items()}
    try:
        r = reqs.parse(form)
    except reqs.RequestError as e:
        if str(e) == "bot":
            return 200, HTML, reqs.form_page("<p><b>Thank you.</b> We will reply by email.</p>").encode("utf-8")
        return 400, HTML, reqs.form_page(f'<p class="err">{e}</p>', form).encode("utf-8")
    if not reqs.allow(handler.client_address[0]):
        return (
            429,
            HTML,
            reqs.form_page('<p class="err">Too many requests from here; try again in an hour.</p>', form).encode(
                "utf-8"
            ),
        )
    store = str(handler.data_dir / STORE_FILE)
    with _lock:
        m = load(store)
        emails = reqs.load_emails(store)
        waiting = [j for j in m.jobs.values() if j.job_id in emails and j.state == "open"]
        if len(waiting) >= reqs.MAX_OPEN:
            return (
                503,
                HTML,
                reqs.form_page('<p class="err">We are not taking new requests right now.</p>', form).encode("utf-8"),
            )
        j = m.post_job(r["name"], r["title"], r["skills"], r["budget"], r["hours"])
        save(m, store)
        emails[j.job_id] = r["email"]
        reqs.save_emails(store, emails)
    msg = f"<p><b>Thank you.</b> Request {j.job_id} received; we will reply to {reqs.html.escape(r['email'])}.</p>"
    return 200, HTML, reqs.form_page(msg).encode("utf-8")


GET_ROUTES = {"/request": request_page}
ROUTES = {"/stripe/funding": funding_webhook, "/request": request_submit}
