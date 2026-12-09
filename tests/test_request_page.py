"""agent-work: clients request work on a public page; the request becomes an open job with the email kept apart."""

import contextlib
import io
import pathlib
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request

from agent_work import requests as reqs
from agent_work.__main__ import main
from agent_work.ops import load

GOOD = {
    "name": "Dana",
    "email": "dana@shop.example",
    "title": "Write 10 product descriptions",
    "skills": "writing, ecommerce",
    "budget": "300",
    "deadline_hours": "48",
}


class RequestPageTests(unittest.TestCase):
    def setUp(self):
        from agent_work.web import make_server

        reqs._hits.clear()
        self.tmp = tempfile.TemporaryDirectory()
        self.data = pathlib.Path(self.tmp.name)
        self.store = str(self.data / "agent-work-market.json")
        self.srv = make_server("127.0.0.1", 0, self.data, "sk_x")
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.tmp.cleanup()

    def call(self, form=None):
        data = urllib.parse.urlencode(form).encode() if form is not None else None
        try:
            with urllib.request.urlopen(urllib.request.Request(self.base + "/request", data=data), timeout=10) as r:
                return r.status, r.read().decode()
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.read().decode()

    def cli(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = main([*argv, "--store", self.store])
        return code, out.getvalue()

    def test_request_becomes_an_open_job(self):
        code, page = self.call()
        self.assertEqual(code, 200)
        self.assertIn('name="website"', page)  # the honeypot
        code, page = self.call(GOOD)
        self.assertEqual(code, 200, page)
        self.assertIn("Request J1 received", page)
        job = load(self.store).jobs["J1"]
        self.assertEqual(
            (job.client, job.state, job.skills, job.budget), ("Dana", "open", ["writing", "ecommerce"], 300)
        )
        self.assertEqual(self.cli("request-email", "J1")[1].strip(), "dana@shop.example")
        self.assertNotIn("dana@shop.example", pathlib.Path(self.store).read_text(encoding="utf-8"))

    def test_bad_input_bots_and_floods(self):
        code, page = self.call({**GOOD, "email": "nope"})
        self.assertEqual(code, 400)
        self.assertIn("email address", page)
        self.assertIn('value="Dana"', page)  # what they typed is kept
        code, page = self.call({**GOOD, "title": "<script>x</script>", "budget": "lots"})
        self.assertNotIn("<script>x", page)
        code, page = self.call({**GOOD, "website": "http://spam.example"})
        self.assertEqual(code, 200)  # bots are told thanks and nothing is saved
        self.assertFalse(pathlib.Path(self.store).exists())
        codes = [self.call(GOOD)[0] for _ in range(6)]
        self.assertEqual(codes, [200] * 5 + [429])
        self.assertEqual(len(load(self.store).jobs), 5)


if __name__ == "__main__":
    unittest.main()
