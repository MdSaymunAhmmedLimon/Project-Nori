# Release to the existing GitHub / Vercel project

This update is for `MdSaymunAhmmedLimon/Project-Nori` and the existing
`project-nori` Vercel project. Keep the current Git integration, domains,
PostgreSQL database, and Redis service. No additional service or dependency is
required by the deployment fixes.

## What changed

- Driver verification uploads are stored on their document row in the database,
  so they survive function restarts and redeployments. Uploads and replacements
  participate in the database transaction. Lists defer the binary data.
- JPEG, PNG, WebP, and PDF documents are limited to 3 MiB. The browser rejects
  oversize selections before sending them; the server enforces the same limit.
  Files download as attachments with `nosniff` and `no-store` headers.
- Drivers download only their own documents. Staff use the existing authorized
  Operations download route. Public `/media/` serving is removed, including in
  local development. Advanced administration uses the protected download link.
- `/health/` verifies both database and cache readiness. `/health/live/` remains
  independent of those services. Redis failures return a generic 503, and cache
  connections have a three-second connect/read timeout in Vercel settings.
- The Vercel build checks production settings, migration completeness, Redis,
  and applied migrations. GitHub quality checks also build static assets and
  check JavaScript syntax.

Small verification documents reuse the existing database deliberately. Include
them in database backup and retention policies; this is not a general-purpose
large-file upload system. Their contents are excluded from API listings.

## Files and migrations to include

The working tree already contained the coupons, preferences, support, profile
photo, reliability, and interface updates. Include **all** modified and new
project source files when committing, especially:

- `accounts/migrations/0007_profile_photo.py`
- `rides/migrations/0008_scheduledride_ride_preferences_riderpreferences.py`
- `rides/migrations/0009_coupon_wallet.py`
- `rides/migrations/0010_data_integrity.py`
- `supportdesk/` including its initial migration
- `drivers/migrations/0005_driverdocument_content.py`
- `.github/workflows/quality.yml`

The document migration adds a nullable column and preserves existing records.
Legacy documents can still be downloaded through the protected routes when
their old files are available on the current host. Files previously lost from
a Vercel instance cannot be recovered by a schema migration: those documents
must be uploaded again. New uploads never write to `MEDIA_ROOT`.

The integrity migration deliberately stops if existing saved places, coupon
codes, reservations, or stops violate the new constraints. It does not delete
or merge customer records. See [the integrity audit](DATA_INTEGRITY.md) if the
build reports a conflict. Back up the database before releasing schema changes.

## Existing Vercel configuration

Keep the repository root as the project root and the settings in `vercel.json`:

| Setting | Value |
| --- | --- |
| Framework | Django |
| Install | `pip install -r requirements.txt` |
| Build | `python scripts/vercel_build.py` |
| Output directory | `staticfiles` |
| Python | 3.12 from `.python-version` |

Vercel detects the Django entrypoint and collects static assets after the
custom build. See [Vercel's Django documentation](https://vercel.com/docs/frameworks/full-stack/django).
The bounded upload size leaves space for multipart framing under Vercel's
[request payload limit](https://vercel.com/docs/functions/limitations).

Keep `DJANGO_SECRET_KEY`, `DATABASE_URL`, and `REDIS_URL` configured in Vercel.
Use a PostgreSQL URL with TLS and a Redis protocol URL, not a REST endpoint.
Keep system environment variables exposed so project hosts and HTTPS origins
are recognized. If you set `PUBLIC_BASE_URL`, use the actual HTTPS origin.
Preview environments must use their own database and cache. Do not upload
`.env`, `.venv`, `.local`, `media`, databases, or `artifacts`; these are ignored.

Do not create a new signing key or replace existing services just for this
release. Preserve the deployed environment's existing credentials.

## Local checks and release

```powershell
.venv/Scripts/python.exe -m pip check
.venv/Scripts/python.exe manage.py check --settings=ride_sharing_app.test_settings
.venv/Scripts/python.exe manage.py makemigrations --check --dry-run --settings=ride_sharing_app.test_settings
.venv/Scripts/python.exe manage.py test --settings=ride_sharing_app.test_settings --noinput
.venv/Scripts/python.exe manage.py collectstatic --noinput --settings=ride_sharing_app.test_settings
.venv/Scripts/python.exe scripts/browser_experience_check.py
```

The full local suite uses SQLite; PostgreSQL concurrency tests need the isolated
PostgreSQL CI service configured in `quality.yml`. Browser suites use disposable
data and a routing fixture. They do not validate live routing, SMTP, payment
credentials, or production service reachability.

Commit all reviewed source changes and push to the existing repository's
connected production branch. The existing Vercel Git integration builds that
commit and applies pending migrations. Check GitHub's **Project quality** result
and the Vercel build result. A successful local check alone does not establish
that the live deployment has the required environment variables or connectivity.

After deployment, check `/health/live/`, `/health/`, `/login/`, and
`/static/webapp/app.js`. Sign in, upload a driver document, reload, download it
from both the driver's account and Operations, and complete a booking and
support request. Unauthenticated and unrelated driver accounts must not be
able to download the document.

## Verification recorded on 4 November 2026

- The full Python suite collected 376 tests: 366 passed and 10 PostgreSQL-only
  tests were skipped on SQLite. The final document/admin changes also passed
  all 10 targeted document tests.
- All 12 browser suites in the quality workflow passed. The journey check now
  verifies upload, reload, database contents, driver download, and staff download.
- A background-tab timing failure in the sound check was corrected by measuring
  a foreground page against its audio clock, while preserving the output
  assertion. Sound and refinement checks then passed.
- Dependency consistency, Django checks, migration drift, JavaScript syntax,
  static collection, and whitespace checks passed.
- Production startup and static collection were exercised with isolated Vercel
  settings. Actual live project inspection was blocked by the Vercel connection's
  missing team grant. No production database was changed and no release was made.

## Existing operational boundaries

Unattended scheduled matching still needs the existing external dispatch
worker when no clients are polling; see [Vercel operations](VERCEL.md).
The demo wallet remains simulated money, payouts record manual transfers,
and real card checkout requires the existing Stripe configuration. Production
road routing and SOS email require their configured providers.
