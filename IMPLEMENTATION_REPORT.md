# Implementation report

**13 December 2026 · The €1 Project**

## What is ready

A working local Windows preview is configured at [the public site](http://127.0.0.1:8000/) and [the admin dashboard](http://127.0.0.1:8000/admin). The running profile uses SQLite, a local job loop and email previews. The original Windows account can display its preview password with `py scripts/show_admin.py` from this workspace. A separate installation generates new credentials. The source bundle excludes .env, the local password, database, broker, logs, imports, backups and installed dependencies. See [README](README.md) for Windows, Linux, Compose and deployment instructions.

The verified preview starts at €0 with no contributors, contacts, websites or published updates. Local sign-in and logout checks generated real audit entries. No real donations, donor identities, endorsements, campaign histories, debt totals or biographical events were added. The illustration is symbolic. [Artwork and prompt](ARTWORK.md).

| Area | Implementation |
| --- | --- |
| Connectors | The admin Integrations panel lists eight connectors. **Installed and tested:** Scrapy, Crawlee Python, Crawlee JavaScript and Mailpop (review only). **Installed, needs configuration:** Scrapyd and gosom, each with its own launcher. **External API only, mock-tested:** Gerapy and OmkarCloud. Settings, versions and test evidence for each are in [REPOSITORIES.md](REPOSITORIES.md). No connector can create a subscriber or grant mailing permission. |
| Discovery | HTTPX retrieves size-limited snapshots from built-in or operator-approved endpoints. Scrapy parses permitted HTML listings. Support includes Common Crawl, SPARQL, Overpass, Geofabrik PBF, Tranco, GitHub, government, nonprofit and authorized directories. CSV, XLSX, JSON, JSONL, TXT, ranked ZIP and PBF readers support incremental insertions. Filters and explicit defaults cover country, region, category and language. |
| Contact management | Separate site and contact tables. Voluntary signup, documented individual entries and authorized file imports. Email normalization, encrypted addresses, keyed exact search and deduplication, MX results, versioned fundraising permission, suppression, export and deletion. Website retrieval cannot create email contacts. |
| Fundraising | Responsive English, French, German and right-to-left Arabic site, €1 and custom amount dialogs, anonymity preference, aggregate-only statistics, configurable goal, progress, story, FAQ, privacy, link sharing, signup and published updates. The story only uses the stated family debt relief purpose. |
| Payments | Server-created Stripe Checkout, signature verification on raw requests, mode, amount, currency and checkout reference checks, duplicate event protection, receipts and cumulative refund handling. A separate HTTPS hosted fundraiser path supports a signed event contract for a provider-specific bridge. Test and live totals are separate. |
| Administration | Overview, Data Sources, Discovered Websites, Contact Database, Subscribers, Fundraising Campaigns, Donations, Analytics, Email Templates, Workers, Logs, Exports, Settings and Project Updates. Light/dark theme, server pagination, contextual filters, exact email lookup, filtered CSV export and SSE metrics. Deployment settings are read-only. |
| Email | Localized confirmation and receipt text, language-specific plain-text templates, previews, fixed-address tests, campaign batches, opt-out links and one-click headers. Audience selection and delivery both require current fundraising permission, a matching language, MX and no suppression. SMTP refusals and authenticated hard-bounce callbacks feed suppression. |
| Infrastructure | FastAPI, SQLAlchemy, Alembic, PostgreSQL, Redis, Celery, React, TypeScript, Vite and Tailwind CSS. Two migration revisions, database indexes, SQL job leases, checkpoints every 500 input rows, batches of 200 campaign recipients, backoff, operator retry, authentication, audit records, and backup tooling. |

## Verification performed

| Check | Outcome |
| --- | --- |
Final regression run, 13 December 2026, after the connector work:

| Check | Outcome |
| --- | --- |
| Python backend suite on local SQLite | **31 passed**, 0 failed, 0 skipped |
| Same suite on the dedicated PostgreSQL 17 test database (`one_euro_test`) | **31 passed** |
| Playwright on Chromium | **5 passed**: 4 platform tests and 1 connector test, against a temporary loopback server with disposable data |
| Real Scrapyd daemon | Included in the 31. A real Scrapyd 1.6.0 process on a free loopback port scheduled the `directory` spider, finished the job, and its item was imported. |
| Real gosom binary | The pinned v1.30.1 Windows release was started on loopback. A fresh server returns `null` for the job list, and the adapter returns `[]`. No search job was submitted. |
| Static checks | Ruff lint and format, TypeScript `tsc --noEmit`, production Vite build, `alembic check` and `pip check` passed. |
| Launcher restart | The server running since 17:06 predated the connector changes, so it was stopped. `Run The Euro Project.bat` started a new one. `/api/public` and `/admin` return 200, and `/api/admin/*` returns 401 without a session. |
| Live admin dashboard | Signed in with the stored preview password and opened all 14 sections with no error alerts. The Integrations panel shows 8 connectors: 4 Installed, 4 Setup required. Sign-out works. |
| From the earlier session (not repeated) | Redis/Celery smoke run with PostgreSQL, Alembic downgrade and re-upgrade, SQLite backup integrity check, Linux wheel dry run, Compose config validation, and public layout review at 1440, 1024 and 390 px. |

### Feature status

| Feature | Status |
| --- | --- |
| Administration dashboard | **Tested**: automated browser tests and a manual walkthrough on the live server |
| Data-source connectors | Scrapy, both Crawlee engines and Mailpop review are **tested end to end**. Scrapyd **tested with a real daemon**. gosom: job-list handling **tested with the real binary**, search and download **mock only**. Gerapy and OmkarCloud **mock only**. See [REPOSITORIES.md](REPOSITORIES.md). |
| Contact management | **Tested**: imports never subscribe, encrypted lookup, suppression, deletion, CSV export, and Mailpop review saves an unsubscribed contact |
| Email to consenting subscribers | **Tested in local preview mode only.** Double opt-in, last-minute opt-out, language and MX gating, unsubscribe links, bounce suppression and the fixed test recipient are covered, with messages written to `.eml` previews. No SMTP server is configured (`SMTP_HOST` is empty), so no real email has been sent. |
| Payments | Stripe Checkout and the signed hosted-fundraiser bridge are **tested with signed test fixtures only**. No credentials are configured. |
| PayPal.Me | **Not implemented.** No PayPal code or setting exists in the application. |
| HTML Email Builder | **Not implemented.** Templates are plain text per language. There is no HTML editor or HTML message part. |

The backend tests exercise authentication and origin rejection, rate limits, validation, imports and filters, real Scrapy parsing, XLSX and PBF reading, DNS fixtures, robots denial, duplicates, interrupted import recovery, consent links, suppression after queueing, contact deletion, safe CSV output, fixed test recipients, bounce handling, localized public updates, payment signatures and replay, refunds, and mode isolation. Connector tests cover each installed engine on a real HTML snapshot, the external service contracts, the gosom empty-list response, nested export fields, refusal to download running jobs, blocked identifiers and hidden credentials. They also check that no connector imports email or phone fields. The browser tests cover contribution controls, privacy, mobile language switching and FAQ, explicit signup consent, login, theme switching, discovery, template creation, update publication, logout, connector selection, the export fallback and Mailpop opt-in separation.

Corrections made during verification include preserving the first site in a duplicate batch, handling an empty optional URL mapping, normalizing test expectations for Scrapy links, rolling SQLite savepoints back with their parent transaction, separating test payments, selecting the visible navigation control on small screens, and accepting gosom's `null` job list. A Playwright connector failure recorded before the last source edits did not recur on the final build. All reported test counts are for the final reruns. The two database runs use the same test cases.

## Activation and remaining limitations

1. **Payment eligibility remains unconfirmed.** [Stripe's own donation rules](https://support.stripe.com/questions/requirements-for-accepting-tips-or-donations) restrict personal transfers and specify conditions for donations. Confirm that a provider accepts this personal purpose in the recipient's jurisdiction. There are no live credentials. Stripe needs both secret keys and configured webhook events. A hosted provider requires an eligible HTTPS fundraiser, a shared signing secret and a trusted integration translating verified events into the documented contract. No third-party account was registered and no payment was initiated. A redirect cannot update the counters.
2. **Email is in local preview mode.** External delivery needs SMTP with STARTTLS, a sender and an approved test recipient. A provider-specific relay must authenticate asynchronous bounce notifications. Live SMTP, inbox placement, real payment-network callbacks and sender reputation were not tested. DNS/MX does not prove mailbox ownership. SMTP acceptance is not proof of inbox delivery. A worker crash after external acceptance but before commit can cause a retry. Reconcile ambiguous SMTP outcomes before requeueing.
3. **Content and target.** Provide a factual debt target if desired, a privacy contact and any further personal details the organizer wants to publish. No target was supplied. The progress track stays empty until a positive goal is configured. Contributor counts group by email or fall back to one per transaction. Disputes, bank payouts and processing fees require separate reconciliation.
4. **Source scope.** No live bulk dataset was harvested. Importers were verified with fixtures and mocked remote responses. Live endpoint access, provider quotas, licensing, terms, attribution and country-specific permissions require source-by-source verification. Some endpoints require an operator-approved host, a non-redirecting URL and custom field mapping. Query sizes are bounded. Site deduplication is by hostname with first-source retention. Checkpoint recovery replays the input to the saved row. This release does not mirror an entire crawl index or automatically synchronize upstream deletions.
5. **Connectors.** To enable Scrapyd, start `Run Scrapyd.bat` and set `SCRAPYD_URL=http://127.0.0.1:6800`. To enable gosom, start `Run gosom.bat` and set `GOSOM_URL=http://127.0.0.1:8080`. Restart the app after either change. Gerapy needs `GERAPY_URL`, `GERAPY_TOKEN`, `GERAPY_CLIENT_ID` and the matching `SCRAPYD_URL`. OmkarCloud needs a paid `OMKARCLOUD_KEY`. Neither has been run against the real service. Google Maps results come under Google's terms and the provider's own restrictions. Confirm you may use them before enabling either Maps connector.
6. **Not built.** PayPal.Me links and an HTML email builder do not exist in this codebase. Treat them as new work if required.
7. **Operations.** Docker Engine was unavailable, so the actual container build and Linux runtime, PostgreSQL dump restoration and full beat scheduling loop were not exercised. Run staging checks before production. This is a single-admin application. Multi-user roles, multi-factor authentication, legal approval, independent security review, load testing, high availability and offsite backup scheduling are outside the verified deployment. Secure access to the server, downloaded CSV files, secrets and retained snapshots. The privacy copy needs review for the actual operator, region and vendors.

No public deployment or unsolicited email was performed.
