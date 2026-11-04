# Booking and visual design

The homepage uses two columns for the booking action and city map. The labelled
demo leaderboard sits in a separate community section below the ride options.
The existing local icons, vehicle artwork, appearance modes, and motion settings
remain available.

The dashboard keeps pickup and destination first. Saved places, popular
destinations, and comfort preferences use native disclosures; scheduling and
multi-stop controls remain available. The map retains the configured tile provider
and attribution, with a coordinated dark treatment, mint road routes, lavender
driver approaches, and distinct pickup, destination, and device markers.

On screens up to 700 pixels wide, the rider form becomes a map-anchored sheet.
Use **Show map / Show booking**, Enter or Space, or swipe the handle to change its
height. Collapsing keeps the route and fare in memory while removing hidden
controls from keyboard navigation. Desktop resizing restores the form. Scrolling
inside the sheet and ordinary page scrolling remain available. Fare review scrolls
the sheet while keeping the map visible. Mobile GPS failures stay visible above
the map controls, and notifications sit above the booking actions.

Assigned trips group the partner's portrait or initials, name, rating, vehicle
plate, road estimate, call action, and messages in one card. Arrival estimates
reuse the existing API; stale GPS and failed estimates retain explicit fallback
messages. Ratings and driver positions are never fabricated.

Initial history, wallet, activity, stats, earnings, and saved-place loads have
accessible placeholders. Refreshes retain the existing content. Empty histories
offer booking or filter reset actions; failed loads leave a readable recovery
message. Placeholder motion is finite and respects reduced-motion settings.

## Profile photos

In **My profile**, upload or remove an optional JPEG, PNG, or WebP portrait.
`POST /api/auth/photo/` accepts multipart field `photo`; `DELETE` removes it.
Authentication and normal session CSRF protection apply. The original upload is
limited to 3 MB and 16 megapixels. It is oriented, cropped to 192 × 192, and
re-encoded as JPEG without original metadata. Processing follows the
[Pillow image operations](https://pillow.readthedocs.io/en/stable/reference/ImageOps.html).

A small JPEG data URL is stored with the account, so photos do not depend on a
writable deployment filesystem. `profile_photo` is read-only on `/api/auth/me/`;
only the dedicated photo endpoint accepts changes. Ride responses include photos
only for participants in assigned, active trips. Public trip links and unaccepted
offers do not contain portraits. The account's own photo is visible in My profile.

Install the updated requirements and apply `accounts.0007_profile_photo`. The
local launcher detects the new Pillow dependency and applies migrations.

## Journey tools and responsiveness

- **Expand map** opens the current map in a large, keyboard-accessible dialog.
  Escape or **Back to workspace** restores the map and focus. Routes, markers,
  location controls, and provider attribution stay attached to the same map.
- **Clear route → Undo** restores endpoints, ordered stops, and the vehicle.
  The old quote is invalidated immediately. Further route edits retire Undo.
  Reload restores the route from this account's session storage for up to 24 hours;
  pickup notes, message drafts, payment details, and fares are not stored there.
- A current-trip shortcut appears when browsing other dashboard sections and
  returns directly to the live trip. It uses the existing current-trip response.
- Rider and driver message chips add text to an editable draft. They preserve
  existing text, respect the message length limit, and send only through **Send**.

Successful location suggestions are kept in page memory for 60 seconds, capped
at 40 queries. Obsolete requests are still cancelled. Unchanged map coordinates
do not start new interpolation loops; identical text/visibility/value updates
avoid extra DOM writes. Fare countdowns update without animation snapshots.
Mobile sheet transitions are finite, interruptible, and respect reduced motion.
These changes introduce no additional periodic API calls or dependencies.

## Checks

```powershell
.venv/Scripts/python.exe manage.py test --settings=ride_sharing_app.test_settings --noinput
.venv/Scripts/python.exe scripts/browser_visual_check.py
.venv/Scripts/python.exe scripts/browser_ease_check.py
.venv/Scripts/python.exe scripts/browser_experience_check.py
.venv/Scripts/python.exe scripts/browser_motion_check.py
.venv/Scripts/python.exe scripts/browser_qc_regressions_check.py
```

The visual check uses disposable records and local map/routing fixtures. It
exercises photos from upload through the assigned driver's card, loading and
empty states, keyboard/touch sheet controls (including swipe then tap), GPS failure
feedback, route preservation, real mobile booking/cancellation, and 390/320 pixel
layouts. Screenshots are in
`artifacts/visual/`. Provider availability and production deployment are separate.

The ease check verifies recovery/expiry and quote invalidation, expanded-map focus,
one explicit message send received by the assigned driver, unchanged GPS updates,
mobile booking/cancellation, and reduced motion. Its screenshots are in
`artifacts/ease/`.
