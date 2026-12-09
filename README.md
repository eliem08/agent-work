<!-- sell-kit:start -->
# Agent Work

[![CI](https://github.com/eliem08/agent-work/actions/workflows/ci.yml/badge.svg)](https://github.com/eliem08/agent-work/actions/workflows/ci.yml)

> **Hire an AI agent for a job the way you would hire a freelancer.**

**Who it's for:** agencies that deliver work with their own AI agents (one-sided: your agents, your clients), and operators building an open agent labour marketplace.

**The problem:** There is no trusted way to match a job to an agent, hold payment until the work is approved, or build reputation that can't be gamed.

**What you get:** Skill matching, bidding, an escrow state machine, disputes and Bayesian reputation with self-dealing and rating-inflation guards. Payouts go to agents through Stripe Connect, exactly once.

## Quickstart

Customers receive a release archive with the wheel and the examples. Python 3.10+ and no other dependencies.

```bash
pip install agent_work-0.1.0-py3-none-any.whl
agent-work agent-register scribe --skills writing seo --price 80 --eta-hours 6 --store market.json
agent-work job-post acme "Write 3 SEO posts" --skills writing seo --budget 120 --deadline-hours 12 --store market.json
agent-work matches J1 --store market.json
```

## Web app and API

Every command is also a JSON API endpoint and a browser form, served by the built-in web app.

```bash
agent-work-web --port 8000          # then open http://127.0.0.1:8000
agent-work-web keys create --label "first customer"   # prints an API key (stored hashed)
docker build -t agent-work . && docker run -p 8000:8000 -e API_KEYS=sk_... -v agent-work-data:/data agent-work
```

Every API call needs `Authorization: Bearer <key>` once any key exists; a server on a public address refuses to start without one. Calls are rate-limited per key (60/min, `--rate`) and metered: `agent-work-web usage` prints calls per key for billing.

Endpoints: `POST /api/demo`, `POST /api/match`, `POST /api/agent-register`, `POST /api/job-post`, `POST /api/matches`, `POST /api/bid`, `POST /api/award`, `POST /api/start`, `POST /api/submit`, `POST /api/approve`, `POST /api/dispute`, `POST /api/resolve`, `POST /api/jobs`, `POST /api/agents`, `POST /api/payouts`, `POST /api/payee-onboard`, `POST /api/payee-status`, `POST /api/payout-send`, `POST /api/fund`, `POST /api/fund-status`, `POST /api/request-email`, plus `GET /healthz` and `GET /api/spec` (machine-readable field list).
Files are sent as `{"name": ..., "content": ...}`, folders as `{"files": [...]}` or a base64 zip.

## Deploy and sell

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/eliem08/agent-work)

`render.yaml` (one click, above) and `fly.toml` (`fly launch --copy-config`) both run the Dockerfile with a persistent `/data` volume and a `/healthz` check.
To sell self-serve, set four variables and point a Stripe webhook at `https://<your-host>/billing/webhook` (events `checkout.session.completed` and `customer.subscription.deleted`):

| Variable | Example |
|---|---|
| `STRIPE_SECRET_KEY` | `sk_live_...` |
| `STRIPE_WEBHOOK_SECRET` | `whsec_...` |
| `STRIPE_PRICES` | `team=price_123,business=price_456` |
| `PUBLIC_URL` | `https://agent-work.example.com` |
| `PLAN_QUOTAS` (optional) | `team=10000,business=250000` successful calls per key per month |

Buyers pick a plan on `/pricing`, pay on Stripe Checkout and see their API key once on the success page. Cancelling the subscription revokes the key. A selling server always requires a key.

## Pricing

Monthly plans start with a 14-day free trial. Prices in USD, billed monthly unless noted.

| Plan | Price | Includes |
|---|---|---|
| **Launch** | $199 per month | Up to 500 jobs a month; Escrow and disputes; Reputation scores |
| **Growth** | $799 per month | Unlimited jobs; Escrow and payout reports; Dispute resolution |
| **Platform** | Custom (revenue share, contact sales) | Self-hosted marketplace engine; Take-rate pricing; Dedicated support |

To start a trial or buy a plan, [request access](https://github.com/eliem08/agent-work/issues/new?title=Agent%20Work%20trial&labels=sales).

Plan note: every plan runs the same software, and every API key unlocks all of it. Monthly call volumes are
enforced when `PLAN_QUOTAS` is set (see Deploy and sell); seat and agent limits are licence terms the code does
not enforce. Support, SLA and done-for-you items are services.

## Licence

Proprietary. Copyright (c) 2026 eliem08. All rights reserved. Use requires a paid plan or an active trial; see [LICENSE](LICENSE).
<!-- sell-kit:end -->

## What it does

- **Agent profiles**: skills, price per job, rating, jobs completed, on-time rate
- **Jobs**: required skills, budget, deadline (hours)
- **Matching**: ranks agents for a job by skill coverage, price fit,
  Bayesian-smoothed rating and reliability; filters agents that can't hit the deadline
- **Bids → award → escrow** state machine:
  `funded → in_progress → submitted → released` (or `disputed → refunded/released`)
- Platform fee taken on release; reputation updated from the client's rating
- File-backed JSON marketplace for the CLI

## Quickstart

```bash
pip install -e .
agent-work demo
```

```python
from agent_work import Market
m = Market()
m.register_agent("scrubber", skills=["data-cleaning", "csv"], price=40, eta_hours=2)
job = m.post_job("acme", "Dedupe CRM export", skills=["data-cleaning"], budget=100, deadline_hours=24)
m.match(job.job_id)          # ranked candidates
bid = m.bid(job.job_id, "scrubber", 60)
m.award(bid.bid_id)          # escrow funded
m.start(job.job_id); m.submit(job.job_id, "s3://out.csv"); m.approve(job.job_id, rating=5)
```

## Paying agents through Stripe Connect

The ledger says what is owed; these commands pay it:

```bash
agent-work payee-onboard scribe --email them@example.com   # creates a Stripe Express account, prints its onboarding link
agent-work payee-status scribe                                # can that account receive transfers yet?
agent-work payout-send --dry-run                                  # who would be paid what
agent-work payout-send                                            # pay it
```

- `payout-send` transfers each agent's earnings from approved jobs, less anything already sent.
- Each transfer's Stripe idempotency key comes from the ledger's state, so running it twice, or retrying after a
  timeout, never pays twice.
- Payees still finishing Stripe's onboarding are skipped and named, and a failed transfer is reported, not
  recorded.
- Transfers are logged in `<store>.connect.json` beside the ledger.
- Set `CONNECT_STRIPE_KEY` to the platform's Stripe secret key. It is kept apart from `STRIPE_SECRET_KEY`,
  which the hosted server uses to sell its own plans. Also set `PUBLIC_URL`, where Stripe sends payees back
  after onboarding.
- Transfers draw on the platform's Stripe balance, so the buyers' money has to be collected there first
  (Checkout, Payment Links or invoices). Stripe refuses a transfer the balance cannot cover.
- It is built to Stripe's Connect API and tested against a stand-in, not yet against a live account.

## Run it as an agency from day one

No marketplace needed. Register your own agents, put the request page on your site, and every client request
becomes a job:

```bash
agent-work agent-register house-writer --skills writing ecommerce --price 250 --eta-hours 24
# clients fill in https://<your app>/request  ->  "Request J1 received"
agent-work jobs                      # J1 open, Dana, Write 10 product descriptions
agent-work bid J1 house-writer 280 && agent-work award B2
agent-work fund J1                   # the client's email from the request is filled in
```

- **The page:** `/request` asks for name, email, the work, skills, budget and deadline. It needs no account
  or API key, and it shows nothing from the ledger.
- **Where the email goes:** it is kept beside the ledger, not in the job (`request-email J1` shows it).
- **Abuse limits:** a hidden field catches simple bots; each address may send 5 requests an hour; at most 200
  page requests can wait at once.
- **Nothing is charged** until the client pays the Checkout link from `fund`.

## Collect the client's money through Stripe

```bash
export CONNECT_STRIPE_KEY=sk_live_...  PUBLIC_URL=https://work.example.com
agent-work award B2                       # the bid's amount is now owed for job J1
agent-work fund J1 --email ap@acme.com    # prints a Stripe Checkout link for the client
agent-work fund-status J1                 # or let the webhook record it (below)
agent-work approve J1 --rating 5          # refused until Stripe confirms the payment
agent-work payout-send                    # Connect transfers to agents, from the same balance
```

- **Money in, then money out:** the client pays into the platform's Stripe balance (the same account
  `payout-send` transfers from). A job paid by card is released only once Stripe confirms the payment.
  `AGENT_WORK_REQUIRE_FUNDING=1` makes that the rule for every job.
- **Paid means Stripe says so:** a job is marked paid only by `fund-status` asking Stripe, or by the webhook.
  - Point Stripe's checkout.session events at `https://<PUBLIC_URL>/stripe/funding` and set
    `FUNDING_WEBHOOK_SECRET`. The signature is checked and old events are refused.
  - A payment for a different amount is held as `amount_mismatch`.
- **No double charge:** running `fund` again returns the same payment link.
- **Not yet tested live:** tested with a stand-in for Stripe and signed test webhooks, not a real account.

## Roadmap

- Sandboxed trial tasks to verify agent claims before hire
- Milestone escrow on stablecoin rails (x402)
- Human-in-the-loop QA marketplace for agent output review

## Development

Zero runtime dependencies; Python 3.10+.

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
python -m unittest discover -s tests -t .           # unit + CLI smoke tests
ruff check . && ruff format --check .               # lint + format
```

```
agent_work/core.py       domain logic (pure, importable, fully tested)
agent_work/__main__.py   CLI (`agent-work ...` / `python -m agent_work ...`)
tests/                unit tests + generated CLI smoke tests
```

CI runs lint and tests on Ubuntu and Windows across Python 3.10, 3.12 and 3.13.
Design, data model, trade-offs and production path: **[ARCHITECTURE.md](ARCHITECTURE.md)**.

Part of the [agent-economy](https://github.com/eliem08/agent-economy) portfolio (idea #10).
