# Coupon campaigns and rider wallet

Riders open **Coupons** in the main navigation (`/offers/`) to discover public
offers, save a code, or use an offer on their next booking. The link preselects
the code; the app validates it against the rider's new server quote. Removing
or editing the code clears the discount. Changing the payment method preserves it.

Operators use `/operations/coupons/` to create, pause, and resume campaigns.
Required permissions are `rides.view_promocode`, `rides.add_promocode`, and
`rides.change_promocode` respectively. They can be assigned through the existing
position system. Staff status alone does not grant campaign powers. Campaign
actions are recorded in the Django admin audit log; pause/resume uses a version
check to reject stale forms. The Django admin coupon view is read-only.

Campaigns support percentage or flat discounts, minimum fare, percentage savings
cap, start/expiry dates, total redemption limits, public/code-only discovery, and
first-trip eligibility. Dates in the campaign form use UTC. Currency comes from
`RIDE_CURRENCY`. Financial terms cannot be edited after creation; create a new
code for changed terms. Referral reward codes are bound to the referring rider.
No promotional discounts are automatically seeded into a live database.

## Booking and money rules

- One coupon per booking and one redemption per rider per campaign.
- Saving or previewing a code does not reserve inventory. Confirmation checks
  eligibility again and locks the campaign row before consuming a redemption.
  PostgreSQL is required for the cross-request locking guarantees.
- First-trip codes can be booked before the rider has any completed trip. That
  rule also applies when reserving in advance; the reservation keeps its savings.
- Discount is rounded half up to two decimals, capped by the campaign and the
  fare, and snapshotted with the code on the booking. Original quotes are retained.
- Cash, configured card payments, Nori Wallet, and SSLCOMMERZ demo all use the net
  fare. Platform fees scale proportionally to the net fare, so discounts also
  reduce driver net earnings. Driver offers show the discounted fare.
- Zero-fare completed rides are marked paid without a provider checkout.
- Failed booking/payment transactions roll back redemption and counters.
  Successful booking retries do not redeem twice; changing a coupon on a reused
  request ID returns 409.
- Reservations redeem once, preserve the discount through expiry/pausing, and
  transfer the same redemption to the dispatched ride. Calendar downloads,
  payment records, history, and receipts show the agreed net fare.
- A confirmed booking consumes its coupon even if later cancelled or unmatched.
  Demo refunds return the net amount charged. Any ordinary cancellation fee is
  separate and is not discounted. These terms appear in the rider UI.
- Existing settled financial records are not rewritten by the migration.

## API

Authenticated rider endpoints:

| Method | Path | Behavior |
| --- | --- | --- |
| GET | `/api/rides/coupons/` | Up to 100 public, personal, saved, or redeemed campaigns with eligibility |
| POST | `/api/rides/coupons/claim/` | Save `{"code":"YOURCODE"}` idempotently |
| POST | `/api/rides/promos/validate/` | Preview `{"code":"YOURCODE","quote_id":"..."}` against an owned, unexpired quote |

Legacy `{"code":"YOURCODE","fare":"250.00"}` estimates remain supported.
Do not send both `fare` and `quote_id`; confirmation always uses the server quote.
Claim and preview APIs are throttled to 30 requests/minute per authenticated user.

`POST /api/rides/` and `POST /api/rides/schedule/` accept optional `promo_code`.
`fare_summary` includes `original_fare`, `discount_applied`, `total_fare`,
`platform_fee`, `currency`, and `coupon_code`. Offer summaries omit the code.

## Verification

`python manage.py test rides.tests.test_coupons` covers eligibility, ownership,
limits, permission/CSRF enforcement, snapshots, payment/refund amounts, zero fares,
retries, failed-payment rollback, reservations, and PostgreSQL last-redemption races.

`python scripts/browser_coupons_check.py` creates an isolated database and checks
staff campaign creation, code claiming, booking and cash receipt, scheduled demo
checkout failure/retry, motion preferences, and 1440/390/320px layouts. Screenshots
are saved in the ignored `artifacts/coupons/` directory.
