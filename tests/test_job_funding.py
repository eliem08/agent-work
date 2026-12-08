"""agent-work: a job paid by card is released only after Stripe confirms the payment (no network)."""

import contextlib
import io
import json
import os
import tempfile
import time
import unittest
from unittest import mock

from agent_work.__main__ import main
from agent_work.funding import Funding

ENV = {"CONNECT_STRIPE_KEY": "sk_test_x", "PUBLIC_URL": "https://market.example"}


def fake_stripe(paid=False):
    def call(method, path, key, form=None, idempotency_key=None):
        if method == "POST":
            return {
                "id": "cs_test_1",
                "url": "https://checkout.stripe.com/c/pay/cs_test_1",
                "expires_at": int(time.time()) + 3600,
            }
        return {"id": "cs_test_1", "payment_status": "paid" if paid else "unpaid", "amount_total": 40000}

    return call


class JobFundingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = os.path.join(self.tmp.name, "market.json")
        self.net = mock.patch("urllib.request.urlopen", side_effect=AssertionError("no network"))
        self.net.start()
        self.cli("agent-register", "scribe", "--skills", "writing", "--price", "400", "--eta-hours", "24")
        self.cli("job-post", "acme", "Write docs", "--skills", "writing", "--budget", "500", "--deadline-hours", "48")
        self.cli("bid", "J1", "scribe", "400")
        self.cli("award", "B2")
        self.cli("start", "J1")
        self.cli("submit", "J1", "--deliverable", "https://docs.example")

    def tearDown(self):
        self.net.stop()
        self.tmp.cleanup()

    def cli(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = main([*argv, "--store", self.store])
        return code, out.getvalue()

    def test_unpaid_card_payment_blocks_release(self):
        with mock.patch.dict(os.environ, ENV), mock.patch("agent_work.funding._call", fake_stripe()):
            code, out = self.cli("fund", "J1", "--email", "ap@acme.example")
            self.assertEqual(code, 0, out)
            self.assertIn("pay 400.00 USD", out)
            self.assertIn("https://checkout.stripe.com/", out)
            self.assertIn("refused", self.cli("approve", "J1", "--rating", "5")[1])
            self.assertIn("[card pending]", self.cli("jobs")[1])
        with mock.patch.dict(os.environ, ENV), mock.patch("agent_work.funding._call", fake_stripe(paid=True)):
            self.assertEqual(self.cli("fund-status", "J1")[0], 0)
        code, out = self.cli("approve", "J1", "--rating", "5")
        self.assertEqual(code, 0, out)
        self.assertIn("released", out)

    def test_require_funding_and_wrong_state(self):
        with mock.patch.dict(os.environ, {"AGENT_WORK_REQUIRE_FUNDING": "1"}):
            self.assertIn("not paid through Stripe", self.cli("approve", "J1", "--rating", "5")[1])
        self.cli("job-post", "acme", "Other", "--skills", "writing", "--budget", "50", "--deadline-hours", "48")
        with mock.patch.dict(os.environ, ENV), mock.patch("agent_work.funding._call", fake_stripe()):
            self.assertIn("after its bid is awarded", self.cli("fund", "J3")[1])
        self.assertFalse(Funding(self.store).doc)
        with open(self.store, encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["jobs"]["J3"]["state"], "open")


class WebhookRouteTests(unittest.TestCase):
    def test_signed_webhook_marks_the_job_paid(self):
        import hashlib
        import hmac
        import pathlib
        import threading
        import urllib.error
        import urllib.request

        from agent_work.web import make_server

        with tempfile.TemporaryDirectory() as tmp:
            store = str(pathlib.Path(tmp) / "agent-work-market.json")
            fb = Funding(store)
            fb.doc["J1"] = {
                "session": "cs_test_9",
                "url": "u",
                "cents": 40000,
                "amount": 400.0,
                "currency": "usd",
                "state": "pending",
                "attempt": 0,
                "expires": 0,
            }
            fb.save()
            srv = make_server("127.0.0.1", 0, pathlib.Path(tmp), "sk_x")
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            url = f"http://127.0.0.1:{srv.server_address[1]}/stripe/funding"
            body = json.dumps(
                {
                    "type": "checkout.session.completed",
                    "data": {
                        "object": {
                            "id": "cs_test_9",
                            "payment_status": "paid",
                            "amount_total": 40000,
                            "metadata": {"ref": "J1"},
                        }
                    },
                }
            ).encode()
            ts = int(time.time())

            def post(secret):
                sig = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
                req = urllib.request.Request(url, data=body, headers={"Stripe-Signature": f"t={ts},v1={sig}"})
                try:
                    with urllib.request.urlopen(req, timeout=10) as r:
                        return r.status, r.read().decode()
                except urllib.error.HTTPError as e:
                    with e:
                        return e.code, e.read().decode()

            try:
                self.assertEqual(post("whsec_a")[0], 503)  # no secret configured: nothing recorded
                with mock.patch.dict(os.environ, {"FUNDING_WEBHOOK_SECRET": "whsec_a"}):
                    self.assertEqual(post("whsec_b")[0], 400)
                    self.assertFalse(Funding(store).paid("J1"))
                    self.assertEqual(post("whsec_a"), (200, "J1: paid"))
                self.assertTrue(Funding(store).paid("J1"))
            finally:
                srv.shutdown()
                srv.server_close()


if __name__ == "__main__":
    unittest.main()
