# The €1 Project

A personal family debt relief website and private consent-based communications dashboard. The site discloses that the organizer is an individual, not a registered charity. It starts with no donations, no subscribers, no target and no invented biographical details. No external emails, payments or downloads are triggered on startup.

- The public site is at [127.0.0.1:8000](http://127.0.0.1:8000/). Choose English, French, German or Arabic. The public story is editable in `web/src/copy.ts`. Publish dated language-specific updates from Project Updates.
- [Administration](http://127.0.0.1:8000/admin) requires the generated password. The admin UI is in English. Development API schemas are at `/docs`.
- See [implementation and testing](IMPLEMENTATION_REPORT.md), [repository selection and licenses](REPOSITORIES.md) and [art credit](ARTWORK.md).

## Quick start on Windows

**Double-click [Run The Euro Project.bat](Run%20The%20Euro%20Project.bat)** in the project folder. On this initialized PC it starts the local app and opens your default browser. Another double-click opens the existing server. Keep the first server window open. Press Ctrl+C in it to stop. Use `py scripts/show_admin.py` for the original Windows preview password.

On a fresh copy, install Python 3.12 with the Windows Python launcher and Node.js 24 with npm first. The batch launcher installs missing dependencies and builds the frontend when absent. Save the password it prints on first setup. For manual setup or development, follow the commands below.

Use 64-bit Python 3.12, Node 22.12+ or Node 24 and PowerShell. Run in the project root. No shell activation is necessary.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe scripts/setup.py
.\.venv\Scripts\python.exe -m alembic upgrade head
npm.cmd --prefix web ci
npm.cmd --prefix web run build
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

**Already initialized Windows workspace**. Skip setup and dependency installation. The private password for the initial preview is protected with Windows DPAPI in the ignored `.local` folder. Run `py scripts/show_admin.py` from the same Windows user account to view it. This command is for the original preview only. Store the password in a password manager. If the file is absent or you want to rotate the password, run `.\.venv\Scripts\python.exe scripts/reset_admin.py` and restart the server. The saved preview copy will then be obsolete.

## Quick start on Linux

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python scripts/setup.py
.venv/bin/python -m alembic upgrade head
npm --prefix web ci
npm --prefix web run build
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Setup creates a private `.env` from [.env.example](.env.example), generates secrets, and prints a random password once. It refuses to overwrite existing settings. Keep `APP_SECRET` backed up separately. It derives independent email encryption, email lookup, session and consent keys. Changing it without migrating the data makes encrypted records unreadable and breaks suppression lookups. Use `scripts/reset_admin.py` to rotate only the admin credential, then restart the API. Rotation invalidates prior sessions.

The native profile uses SQLite, a local worker thread and private `.eml` previews under `data/outbox`. Run one API process with this profile. DNS queries for saved addresses are real. Without Internet access, those jobs retry and contacts stay ineligible. Use the same origin as `PUBLIC_URL`, including the hostname and port. For frontend development, set `PUBLIC_URL=http://127.0.0.1:5173`, restart the API, then run `npm --prefix web run dev -- --host 127.0.0.1` and browse that address. Rebuild the static bundle before serving it from FastAPI.

## Docker Compose and deployment

Use Linux containers on Windows or Linux with Compose v2 or newer. Initialize the secrets once with Python and argon2-cffi installed as above. Node runs inside the multi-stage build. Stop the native server first if it occupies port 8000.

```bash
docker compose config --quiet
docker compose up -d --build
docker compose ps
docker compose logs -f api worker beat
```

A one-shot migration service upgrades PostgreSQL before API, Celery workers and a single beat scheduler start. Redis is the broker and shared rate limiter. Only the API port is published, on loopback. Snapshots are shared across API and worker containers. Compose overrides the native database, Redis and data directory values. PostgreSQL data is independent from the local SQLite database. Keep the generated hex database password URL-safe. A password change on an initialized PostgreSQL volume must also be applied in PostgreSQL.

Use `docker compose up -d --scale worker=3` for multiple workers on one host. The scheduler polls durable jobs every two seconds. The worker claims a ten-minute lease with a conditional update. It renews the lease at import checkpoints. Delivery and campaign jobs recheck state, and lost broker messages can be dispatched again. Jobs get up to four attempts with backoff. Inspect Workers and Logs before retrying permanent failures. Celery's 120 tasks/minute rate is per worker instance. Data requests are spaced at least five seconds apart per host across Redis-backed workers. The local profile uses in-process limits. The API streams public totals and authenticated metrics via SSE, with short-lived shared aggregates.

For managed services, use `DATABASE_URL=postgresql+psycopg://...`, `REDIS_URL=rediss://...` in the native environment and a shared `DATA_DIR`. Run the migration, API, `celery -A app.worker:celery worker --loglevel=INFO` and `celery -A app.worker:celery beat --loglevel=INFO` as separate Linux services. Use a single scheduler. Keep the broker private. Never expose it to browsers.

### Before launching publicly

1. Set `PRODUCTION=true`, the final HTTPS origin in `PUBLIC_URL`, a monitored `PRIVACY_EMAIL`, and an identifiable `SOURCE_USER_AGENT` with contact details. Supply a truthful whole-euro `GOAL_EUR` if there is a documented target. Zero leaves the goal unpublished and the track empty. Edit and verify all four story and privacy translations. Set retention and deletion procedures appropriate for the operator and jurisdiction.
2. Use a reverse proxy terminating TLS in front of port 8000, such as Caddy with a site block containing `reverse_proxy 127.0.0.1:8000`. Pass the original Origin and Host, allow long-lived responses and disable response buffering on `/api/events`. Enforce request body limits at the proxy, especially for chunked uploads. Only trust forwarded addresses from the actual proxy. Configure Uvicorn's `FORWARDED_ALLOW_IPS` for that address if applicable. Exclude query strings, consent URLs, private exports, credentials and webhook bodies from logging. Restrict access to the admin interface and login via your network where possible.
3. Protect secrets, database, Redis, volumes and backups. Use encrypted disks and TLS to external services. Use an outbound firewall to block internal networks and metadata endpoints from download workers. Allow only reviewed public hosts. A DNS check alone cannot prevent rebinding. Keep the local preview outbox out of production.
4. Configure and test an eligible payment account and an authenticated mail sender. Do not launch personal fundraising through a provider that has not approved the use case. Confirm fund recipient, fees, payment minimums, anonymity and refund behavior. Never represent this as a tax-deductible charity.
5. Recreate services after environment changes with `docker compose up -d --build --force-recreate`. Verify health, SMTP receipts, opt-out links, webhook signatures and restoration from backup on an isolated deployment first. Use `docker compose down` to stop. Preserve named volumes.

## Payments

No keys means the contribution dialogs remain available and show that payment is closed. The frontend never handles card data. Amounts sent to the API are integer euro cents from 100 through 1,000,000. Select **one** payment path.

**Stripe Checkout** uses `STRIPE_KEY` and `STRIPE_WEBHOOK_SECRET` with `STRIPE_LIVE=false` and an sk_test key in development. For local forwarding use `stripe listen --forward-to http://127.0.0.1:8000/api/stripe` and the listener's signing secret. Start a Checkout session from this app. Arbitrary CLI sample events have no matching local reference. Subscribe the deployed webhook to `checkout.session.completed`, `checkout.session.async_payment_succeeded`, `checkout.session.expired` and `charge.refunded`. Use card Checkout and an account-specific endpoint secret. Only after confirming eligibility, use production with `STRIPE_LIVE=true` and a live key. Test and live totals are separated.

[Stripe's donation requirements](https://support.stripe.com/questions/requirements-for-accepting-tips-or-donations) require a qualifying charitable purpose and restrict personal transfers. Eligibility for family debt relief is unconfirmed. See [restricted businesses](https://stripe.com/legal/restricted-businesses) and [signed webhook guide](https://docs.stripe.com/webhooks). Do not describe a personal transfer as a sale.

**Hosted fundraiser** is an alternative for an approved provider. Set `HOSTED_NAME`, a direct HTTPS `HOSTED_URL` and an independent random `HOSTED_SECRET` of at least 32 characters. Leave Stripe credentials empty. URL substitutions are `{amount}` in decimal euros, `{cents}`, `{lang}` and `{anonymous}` as true or false. Map them only to parameters your provider supports. If a provider has no prefill parameters, the contributor must confirm their choices on the hosted page. Disable any public donor listing there.

Configure a trusted server-side bridge that verifies the provider's own events, restricts them to this campaign, and sends the following contract to `POST /api/hosted-event`. This adapter needs a provider-specific bridge. A redirect by itself never changes the counters. Example **test fixture only**:

```json
{"event_id":"test_event_1","transaction":"test_transfer_1","status":"paid","currency":"eur","amount":100,"live":false,"language":"en","anonymous":true}
```

Send `X-Event-Time` as Unix seconds and `X-Signature` as lowercase hex HMAC-SHA256 over the timestamp, a dot and the exact UTF-8 body using `HOSTED_SECRET`. The allowed clock difference is five minutes. Send a unique event ID per event, a stable transaction identifier, original amount in cents and the cumulative `refunded` cents on a `refund` event. Retry a 409 for a refund arriving before its payment. Hosted `live` must equal `PRODUCTION`. Optional `email` is used for a receipt and keyed contributor count. Never put the secret in a client, query string or payment URL.

The site counts paid transactions less full refunds, sums receipts net of refunds before fees, and counts distinct keyed checkout emails. Where no email is available, a payment counts as a separate contributor. This is an estimate of individuals. The anonymous flag records the preference. The application publishes aggregate figures only for everyone. Provider billing records can identify payers. Reconcile disputes, fees, unsupported provider events and bank payouts separately.

## Discovery and contact operations

Open Data Sources. Record a source and reuse reference, confirm authorization and queue the import. Workers shows processed position, accepted count, attempts and errors. Imports are insert-only by canonical hostname, keeping the first record and its license. A repeat run adds new hosts. It does not update prior metadata or crawl the discovered sites. Import snapshots are size limited and removed after successful processing. Failed jobs retain snapshots to resume. Remove expired failures and partial downloads under a documented retention schedule.

| Adapter | Configuration and scope |
| --- | --- |
| Local file | UTF-8 CSV with headings, first XLSX worksheet, JSON array, JSONL objects, TXT with one URL per line. Optional ranked ZIP or OSM PBF. |
| Common Crawl | Enter an available index and one domain, for example `CC-MAIN-2025-30 example.org`. Retrieves page zero of CDX results. |
| Wikidata | A class QID such as `Q3918`. Up to 500 direct instances with P856 websites. |
| OpenStreetMap | Two-letter uppercase country code. Bounded Overpass query for website tags, up to 500 results. Prefer a small regional extract for heavy queries. |
| Geofabrik | Approved direct HTTPS .osm.pbf file under download.geofabrik.de. Choose PBF. Use an extract within your size budget. |
| Tranco | Supply an approved direct snapshot URL or upload the ranked ZIP. CSV inside the ZIP has rank and domain. Record its list identifier and terms. |
| GitHub | A reviewed raw.githubusercontent.com HTTPS data file, preferably a commit-pinned URL. |
| Government, nonprofit and authorized directories | Add exact HTTPS hosts to `DATA_HOSTS`, restart services, choose a structured feed or one HTML listing and CSS scope. HTML processing checks robots rules and extracts external HTTP links with Scrapy. No authentication bypass, browser execution or linked-site traversal. |

Redirects are disabled. Use a verified final URL. No cookies, credentials or signed query strings in locators. Limits are `MAX_DATA_MB` per snapshot and at most 10 MiB per contact file. Structured website columns are `url`, `website` or `domain`. Map other URL keys and choose a JSON iterator path such as `results.item` in the form. Country, region, category and language filters are case-insensitive exact matches. Missing metadata does not match unless an operator supplies a valid dataset default. Do not infer language or geography from a domain. See [source terms](REPOSITORIES.md) before enabling any source. Credit © OpenStreetMap contributors under [ODbL](https://www.openstreetmap.org/copyright) where applicable, including in redistribution.

Use Contact Database for manually documented voluntary or designated inquiry addresses and authorized CSV, XLSX, JSON, JSONL or TXT files. Structured files need `email` and may include `category` and `language` (en, fr, de or ar). Import permissions and mailing consent are independent. Neither an import, an admin entry, a website nor a donation can grant mailing permission. Search encrypted addresses by complete email. Category and source also support text search. Export filtered CSV from a table or full CSV from Exports. Treat exported files as sensitive. Deletion removes the contact and its local mail previews, unlinks delivery records and retains a keyed suppression identifier. Suppression is permanent in the UI.

## Email

Set `SMTP_HOST`, `SMTP_PORT` (587 by default), `SMTP_USER`, `SMTP_PASSWORD`, `MAIL_FROM` and one operator-controlled `TEST_RECIPIENT`. Use STARTTLS and configure domain authentication with the provider. Without a host the development profile writes private previews. Production requires SMTP for signups and campaigns. For local confirmation, open the .eml file in a mail client to decode the full link.

1. A subscriber checks the explicit fundraising and updates box and submits the public form. A confirmation link expires after 48 hours. Opening a link alone does not change consent. DNS MX verification checks domain routing only.
2. Save plain-text templates per language. Preview and test before sending from Email Templates. The test target is fixed server-side. The campaign audience and each delivery require matching language, valid confirmation, MX and no suppression. Every campaign has a signed unsubscribe link and one-click headers.
3. Use Analytics and Campaigns to review delivery history. Sent means SMTP accepted the message. It cannot guarantee inbox delivery. For asynchronous hard bounces, forward a verified provider event from a trusted relay to `POST /api/bounces` with `Authorization: Bearer <BOUNCE_SECRET>` and JSON containing `email`. This suppresses the address and attributes a bounce to the latest sent message where available. SMTP 5xx recipient refusals are also suppressed. Never give a public browser this secret.

## Tests, migrations and backups

With the development dependencies installed, run from the project root. On Windows substitute `.\.venv\Scripts\python.exe` for `.venv/bin/python` and `npm.cmd` for `npm`.

```bash
.venv/bin/python -m pytest -q
.venv/bin/python -m alembic check
npm --prefix web run build
cd web
npx playwright install chromium --only-shell
npm test
```

The Playwright harness runs a temporary loopback server on port 8123. Test SMTP and payment calls are isolated. Set `TEST_DATABASE_URL` to a dedicated PostgreSQL URL ending in `/one_euro_test` for the backend suite. **Tests drop and rebuild tables in this isolated database.** Never point tests at an operational database. On Linux install browser system dependencies if required. For schema changes update SQLAlchemy models, generate an Alembic revision, review it, back up, upgrade, then run `alembic check`.

Use the following commands from the project root with the active Python environment. Schedule regular runs using Task Scheduler or cron, copy backups off-host with encryption and exercise recovery.

```bash
python scripts/backup.py --sqlite data/project.db
python scripts/backup.py
```

The second command creates a PostgreSQL custom-format dump using Compose and checks the archive catalog. Both save to `backups/`. For SQLite, stop the application, restore the backup to a fresh database path, point `DATABASE_URL` to it, upgrade migrations and check integrity. For Compose restore to a new, empty database for verification. Substitute your actual filename.

```bash
docker compose exec -T db createdb -U euro euro_restore
docker compose cp backups/FILE.dump db:/tmp/restore.dump
docker compose exec -T db pg_restore -U euro --no-owner --exit-on-error -d euro_restore /tmp/restore.dump
docker compose exec -T db psql -U euro -d euro_restore -c "SELECT count(*) FROM contacts"
```

Keep a matching encrypted copy of secrets and any pending snapshot files. Database dumps exclude files, broker state and email previews. Reconcile external payment and SMTP outcomes, invalidate restored sessions and review outstanding jobs and suppressions before switching the deployment to a restored database. Avoid re-sending messages already accepted externally.
# 1e
