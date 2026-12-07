
# Nori ride sharing

A Django application with rider and driver dashboards, fare estimates, matching,
trip tracking, scheduled rides, cash and optional Stripe payments, ratings,
saved places, trip sharing, and support tools.

## Latest update

The release review keeps the existing GitHub repository and Vercel project.
Driver verification documents now persist in PostgreSQL with private downloads
and a 3 MB upload limit. Readiness checks cover both PostgreSQL and Redis, and
the build rejects missing migrations before applying schema changes.
Include all new source files and migrations when pushing this update.
See [the existing-deployment release guide](docs/RELEASE.md).

Expand the live map, return to an active trip from other dashboard sections, and
add editable quick replies to trip messages. Clear a route with Undo, or resume
your route and vehicle after a reload. Lighter live updates, briefly cached place
suggestions, and interruptible mobile sheet transitions improve responsiveness.
See [journey tools and checks](docs/VISUAL_DESIGN.md#journey-tools-and-responsiveness).

The homepage and booking workspace now share a clearer map-first design, a
collapsible mobile booking sheet, grouped driver details, real profile-photo
uploads, and consistent loading and empty states. Install the updated requirements
and apply `accounts.0007_profile_photo`; `python run.py` handles both locally.
See [visual design and verification](docs/VISUAL_DESIGN.md).

Vehicle selection now has a brief color-matched glow, and booking/trip updates
have a light sweep beneath the trip heading. These effects work with mouse,
touch, and keyboard, follow the Appearance setting, and stop for reduced motion.
Printed receipts keep a clean white background without the screen's 3D texture.
See [motion behavior and browser checks](docs/MOTION.md).

Operations records now show agreed fares after coupon savings, with separate
payment status, clearer tables, and accurate result counts. Page transitions,
table row entrances, and native form submission feedback respect motion settings.
New database constraints protect saved-place names, coupon codes, reservations,
and route stops; chat request IDs make retries safe after a lost response.
Apply migration `rides.0010_data_integrity`. See [data integrity and interface
refinement](docs/DATA_INTEGRITY.md) for the read-only audit and verification.

The interface now has a more consistent visual system, clearer booking guidance,
and dashboard links that survive reloads and browser Back/Forward. Offline
feedback, bounded API requests, safe error pages, request references, and
separate liveness/readiness endpoints improve recovery and troubleshooting.
See [interface quality, diagnostics, and verification](docs/QUALITY.md).

Interaction motion now includes animated input focus, button presses, a sliding
workspace highlight, native dialog/disclosure transitions, outgoing content fades,
smooth panel/list resizing, and automatic field-update feedback. The header's
**Motion** control offers cinematic, calm, and off modes;
device reduced-motion preferences take priority. See [motion behavior and browser
checks](docs/MOTION.md).

**Help & support** now includes searchable answers, private requests linked to
your trips, conversation history, in-app reply notifications, and reopening after
resolution. Riders and drivers can use **Get help with this trip** from the trip
panel or open `/support/`.

The **Support queue** gives authorized staff assignment controls, private notes,
public replies, resolution history, queue counts, and filters for unassigned,
owned, and older requests. Stale staff decisions are rejected while preserving
the unsent draft. The new GitHub Actions workflow checks migrations, the full
Python suite, PostgreSQL transactions, and desktop/mobile browser workflows.
See [support workflows and release checks](docs/SUPPORT.md).

## Pickup and comfort preferences

Riders can now save comfort preferences in **My profile → Your ride, your way**,
then add a pickup note or override their choices under **Make it your ride** when
booking. The fare review, active trip, and reservation cards show the selected
details. Assigned drivers see them during the trip; public share links and
unaccepted offers do not expose them.

Immediate and scheduled bookings keep their own snapshot, so later changes to
saved preferences do not alter existing bookings. Pickup notes are limited to
300 characters and are not saved as account defaults or browser route drafts.
Comfort options are requests, not guarantees of assistance or vehicle capacity.

Apply the new migration locally before starting an existing installation:

```powershell
.venv/Scripts/python.exe manage.py migrate --settings=ride_sharing_app.local_settings
```

For the configured deployment database, run `python manage.py migrate`; the
existing Vercel build also applies migrations. No new dependencies are needed.

## Performance

Performance improvements reduce the 20-trip history fixture from 104 database
queries to five, reservations from 22 to three, and chat from 24 to two. Dashboard
polling and rendering also do less repeated work. Include the two new index
migrations when pushing to GitHub; Vercel's existing build applies them.
See [performance measurements and deployment details](docs/PERFORMANCE.md).

## Reservation features

Manage upcoming reservations in **My trips**: change pickup times, download a
calendar reminder, or cancel. Scheduled dispatch now preserves the reserved fare
after quote expiry and prevents cancellation/dispatch races. Existing Vercel
PostgreSQL tables are reused. The reservation feature itself needs no new columns
or dependency; the subsequent performance update adds database indexes.

- [Project findings and feature research](docs/FEATURE_RESEARCH.md)
- [Vercel deployment and database setup](docs/VERCEL.md)
- [REST API](docs/API.md)

## Local development

Use Python 3.11 or newer:

```powershell
python run.py
```

The launcher creates the project virtual environment, installs dependencies if
needed, prepares the local database, and serves the app at
`http://127.0.0.1:8000/`. Local development uses separate settings from Vercel.

## Demo wallet and prepayments

Riders can open **Nori Wallet** to add simulated credits through the local
SSLCOMMERZ demo checkout. Wallet and direct demo prepayments work for immediate
rides and advance bookings. Cancelled demo bookings are refunded, and completed
trips support star ratings and feedback tags. No payment credentials or real
money are involved. See [demo payment behavior and API](docs/DEMO_PAYMENTS.md).

## Admin dashboard

The app now provides separate rider, driver, administrator, moderator, and custom
team workspaces. Start with **Admin dashboard → Positions & access** to create a
category, choose its powers, and invite an existing user. Every new position follows
**admin invitation → user acceptance → final admin approval or rejection**.
Acceptance alone grants no powers. Invitations expire after seven days, decisions
are recorded, and admins can withdraw invitations or revoke approved positions.
See [positions, notifications, and cancellation](docs/POSITIONS.md).

Staff sign-ins open `/operations/`. The dashboard includes driver approvals,
searchable rides and users, payout processing, SOS alerts, lost-item follow-up,
and the existing revenue and cancellation reports. Ordinary rider and driver
accounts cannot access these pages.

Create your first administrator locally with:

```powershell
python manage.py createsuperuser --settings=ride_sharing_app.local_settings
```

Vercel and Docker Compose provision **Saymun** as the first administrator. For
existing installations, migration 0008 grants Saymun ownership and removes staff
and superuser status from other accounts. This runs once, so staff appointments
made afterward survive redeployment.

Sign in at `/login/` and open **Operations → Manage administrators**. Select an
existing user, enable **Staff status**, choose the groups or permissions needed
for their duties, and save. They can then sign in to Operations. Reserve
**Superuser status** for people who should have full control of the installation.

Approved riders with a current license can open **Ride offers → Offer a ride**
on their personal dashboard. They can type each endpoint or choose an address
saved under **My profile → Saved places**. Upcoming offers appear on personal
dashboards, with exact saved-address matches (ignoring case) first.

Open **Rider approvals → Review application** to inspect a rider's license,
vehicle, and documents. Approval requires an active rider account, an unexpired
license, a vehicle, and acceptance of every submitted document. New rider approvals
also require a Rider-position invitation and the rider's acceptance. Complete
the final decision in **Positions & access**. Previously approved riders keep
their existing access. Approval allows
the rider to go online after sharing a recent location. Requesting changes takes
the rider offline, sends the review note, and records the staff decision. Editing
rider/vehicle information or replacing documents requires another review.

Customers choose a passenger count when booking. Motorbikes take one passenger at ৳15/km,
cars take up to two at ৳25/km, premium cars take up to two at ৳30/km, and XL takes
up to six at ৳33/km. Each booking adds 15% VAT on the distance fare and one ৳40 service
charge. A customer can record an optional tip after the trip.

Payout actions record approvals and completed transfers; they do not send money.
Paid and rejected payouts cannot be changed through this dashboard. User access
controls protect staff accounts and users with active rides.

## Road routes and live trips

Trip quotes use road distance and driving time from an OSRM-compatible service,
including intermediate stops in their selected order. The map displays the same
road geometry saved with the quote. Driver pickup distances also use road routes;
straight-line distance is only a preliminary geographic filter. Routing failures
return a retryable error instead of estimating a fare from a straight line.

Set `ROUTING_BASE_URL` and `ROUTING_TIMEOUT_SECONDS` in the environment to configure
the router. Local development defaults to `https://router.project-osrm.org` with
an eight-second timeout; production should use a dedicated OSRM-compatible service
with both Route and Table APIs. Driving times are estimates, without live traffic.
Existing quotes retain their original agreed fares and distances. Apply migrations
with `python manage.py migrate --settings=ride_sharing_app.local_settings` locally
or `python manage.py migrate` for the configured deployment database.

The trip map keeps the road route visible when changing fare options and restores
an unfinished route in the same browser tab after reload. A purple road line shows
the driver's approach to pickup. Use **Show my location** to enable a moving blue
device marker, GPS accuracy circle, and **Follow me**. Drivers can also use **Share
location** to send their movement to the rider. Location requires browser permission
and HTTPS (localhost works for development); tracking stops when the page closes
or the user selects **Stop location**. GPS updates can pause when a mobile browser
is in the background.

The trip's **Messages** panel lets its rider and assigned driver chat until the
ride ends, with live updates and polling recovery. Drafts survive trip status
updates, failed sends keep their text, and previous messages remain readable in
trip history. Other accounts cannot access the conversation.

## Journey workspace

The rider dashboard includes a multi-stop planner (up to eight intermediate
stops), numbered map markers, and controls to reorder or remove stops. Stops
are included in the road route and fare, and the draft survives a tab reload.
**Go there again** uses your own completed trips and requests a fresh fare.

**Quick actions** opens with its button or Ctrl/Cmd+K. Search for a workspace
screen, saved places, scheduling, location, or safety, then use arrow keys and
Enter to open it. Escape closes the menu.

Active trips show journey progress and a road-based pickup/destination estimate
when fresh driver GPS is available. Multi-stop journeys show the full booked
travel estimate rather than claiming an inaccurate remaining time. Estimates
do not include live traffic. Quotes show their actual expiry countdown and
disable confirmation when expired.

Drivers have a readiness checklist, performance summaries, document uploads
and review feedback, and payout requests with status history. Rider statistics
show completed journeys and frequently travelled routes. The responsive UI
supports keyboard navigation and reduced-motion preferences.

## Checks

```powershell
python manage.py test --settings=ride_sharing_app.test_settings --noinput
python manage.py makemigrations --check --dry-run --settings=ride_sharing_app.test_settings
```

Optional desktop/mobile browser verification (Windows):

```powershell
.venv/Scripts/python.exe -m pip install -r requirements-dev.txt
.venv/Scripts/python.exe scripts/browser_smoke.py
.venv/Scripts/python.exe scripts/browser_experience_check.py
.venv/Scripts/python.exe scripts/browser_preferences_check.py
.venv/Scripts/python.exe scripts/browser_support_check.py
```

The browser script uses installed Edge on Windows, or a Playwright Chromium
installation / `BROWSER_EXECUTABLE`. It uses a disposable database and saves
screenshots under the Git-ignored `artifacts/browser/` directory. PostgreSQL
concurrency checks are skipped by SQLite and need an isolated PostgreSQL test
database to run. The experience check uses a local routing fixture to verify
multi-stop bookings, quote expiry, keyboard navigation, arrival estimates,
payouts, document submission, and mobile layout. It isolates both database and
uploads and writes screenshots to `artifacts/experience/`.
The preferences check exercises saved defaults, booking overrides, driver
visibility, scheduled dispatch, and 390/320px layouts using disposable data.
Its screenshots are saved to `artifacts/preferences/`.

## Coupons and cinematic interface

The shared interface now includes a midnight theme and distinct transitions for
navigation, fare review, coupons, booking, trip milestones, and dialogs. Use the
header's **Motion** control for cinematic, calm, or off; device reduced-motion
preferences are respected. See [motion behavior](docs/MOTION.md).

Riders can discover/save codes at `/offers/`. Authorized operators manage
campaigns at `/operations/coupons/`. Discounts carry through cash/card, demo
prepayments, scheduled rides, and receipts. See [coupon rules and API](docs/COUPONS.md).
Run `python manage.py migrate` when upgrading an existing installation.
Run `python scripts/browser_coupons_check.py` for the complete coupon browser flow.

## GitHub and Vercel

Push the project source, including new files, to your connected GitHub repository
and redeploy with the existing Vercel settings. Keep credentials in Vercel
environment variables; `.env`, local databases, `.venv`, and artifacts are ignored.
Production requires PostgreSQL (`DATABASE_URL`) and Redis (`REDIS_URL`).

Scheduled matching runs during active client polling. With no active clients,
unattended dispatch requires the external worker described in the deployment
guide. A calendar reminder does not reserve a driver or guarantee pickup.
