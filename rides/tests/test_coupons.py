import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from threading import Barrier

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.cache import cache
from django.db import connections
from django.test import Client, TransactionTestCase, skipUnlessDBFeature
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.test import APITestCase

from payments.models import DemoPrepayment, Payment, Wallet
from rides.coupons import validate_code
from rides.fares import fare_summary
from rides.models import PromoCode, PromoUsage, Ride, RideQuote, SavedCoupon, ScheduledRide
from rides.services import dispatch_scheduled_ride, request_ride, transition_ride
from rides.tests.routing_fixtures import mock_routing
from rides.tests.test_workflow import make_driver


def quote_for(user):
    return RideQuote.objects.create(rider=user, pickup_label="Banani", destination_label="Gulshan",
        pickup_latitude="23.810300", pickup_longitude="90.412500", destination_latitude="23.780600",
        destination_longitude="90.419300", distance_km="5.00", estimated_minutes=20,
        fare="250.00", platform_fee="37.50", currency="BDT", expires_at=timezone.now() + timedelta(minutes=10))


class CouponTests(APITestCase):
    def setUp(self):
        cache.clear()
        mock_routing(self)
        self.rider = get_user_model().objects.create_user(username="rider", email="rider@example.com")
        self.other = get_user_model().objects.create_user(username="other", email="other@example.com")
        self.driver = make_driver("driver", is_online=False)
        self.quote = quote_for(self.rider)
        self.promo = PromoCode.objects.create(code="NEXT20", discount_percent=20, is_public=True)
        self.client.force_authenticate(self.rider)
        self.payload = {"quote_id": str(self.quote.pk), "request_id": str(uuid.uuid4()), "payment_method": "CASH", "promo_code": "next20"}

    def book(self, **changes):
        response = self.client.post("/api/rides/", self.payload | changes)
        self.assertEqual(response.status_code, 201, response.data)
        return Ride.objects.get(pk=response.data["id"])

    def finish(self, ride):
        ride.driver = self.driver
        ride.status = "IN_PROGRESS"
        ride.save()
        transition_ride(self.driver, ride.pk, "complete")
        return Payment.objects.get(ride=ride)

    def test_preview_uses_owned_quote_and_capped_percentage(self):
        self.promo.max_discount = Decimal("35.01")
        self.promo.save()
        response = self.client.post("/api/rides/promos/validate/", {"code": " next20 ", "quote_id": str(self.quote.pk)})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["discounted_fare"], "214.99")
        self.assertFalse(PromoUsage.objects.exists())
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.post("/api/rides/promos/validate/", {"code":"NEXT20", "quote_id":str(self.quote.pk)}).status_code, 404)

    def test_preview_rejects_expired_or_ambiguous_quotes(self):
        self.quote.expires_at = timezone.now() - timedelta(seconds=1)
        self.quote.save()
        for data in ({"quote_id":str(self.quote.pk)}, {"quote_id":str(self.quote.pk), "fare":"1.00"}, {}):
            self.assertEqual(self.client.post("/api/rides/promos/validate/", {"code":"NEXT20"} | data).status_code, 400)

    def test_completion_uses_snapshot_with_proportional_fee_and_receipt(self):
        ride = self.book()
        self.promo.discount_percent = 99
        self.promo.save(update_fields=["discount_percent"])
        payment = self.finish(ride)
        self.assertEqual(payment.amount, Decimal("200.00"))
        self.assertEqual(payment.platform_fee, Decimal("30.00"))
        self.assertEqual(payment.status, "PENDING")
        self.client.force_login(self.rider)
        # Resolve the named URL to protect this check from route naming assumptions.
        from django.urls import reverse
        receipt = self.client.get(reverse("webapp:receipt", args=[ride.pk]))
        self.assertContains(receipt, "NEXT20")
        self.assertContains(receipt, "200.00")
        self.assertContains(receipt, "50.00")
        self.quote.refresh_from_db()
        self.assertEqual(self.quote.fare, Decimal("250.00"))

    def test_idempotency_includes_coupon_and_only_counts_once(self):
        self.book()
        self.assertEqual(self.client.post("/api/rides/", self.payload).status_code, 200)
        self.assertEqual(self.client.post("/api/rides/", self.payload | {"promo_code":""}).status_code, 409)
        self.promo.refresh_from_db()
        self.assertEqual(self.promo.uses, 1)
        self.assertEqual(PromoUsage.objects.count(), 1)

    def test_full_discount_is_settled_without_external_checkout(self):
        self.promo.discount_percent = 100
        self.promo.save()
        payment = self.finish(self.book())
        self.assertEqual(payment.amount, 0)
        self.assertEqual(payment.platform_fee, 0)
        self.assertEqual(payment.status, "PAID")
        self.assertIsNotNone(payment.paid_at)

    def test_flat_discount_never_makes_fare_negative(self):
        self.promo.discount_percent = None
        self.promo.discount_flat = 300
        self.promo.save()
        self.assertEqual(fare_summary(self.book())["total_fare"], "0.00")

    def test_wallet_charges_and_refunds_only_discounted_amount(self):
        wallet = Wallet.objects.create(user=self.rider, currency="BDT", balance=200)
        ride = self.book(payment_method="WALLET")
        wallet.refresh_from_db()
        self.assertEqual(wallet.balance, 0)
        self.assertEqual(ride.payment.amount, 200)
        self.assertEqual(ride.payment.platform_fee, 30)
        transition_ride(self.rider, ride.pk, "cancel")
        wallet.refresh_from_db()
        self.assertEqual(wallet.balance, 200)
        self.assertEqual(PromoUsage.objects.count(), 1)

    def test_failed_payment_rolls_back_coupon_and_booking(self):
        for changes in ({"payment_method":"WALLET"}, {"payment_method":"SSL_DEMO", "demo_channel":"BKASH", "demo_outcome":"FAILED"}):
            response = self.client.post("/api/rides/", self.payload | changes)
            self.assertIn(response.status_code, (400, 409))
            self.assertFalse(Ride.objects.exists())
            self.assertFalse(PromoUsage.objects.exists())
            self.assertFalse(DemoPrepayment.objects.exists())
            self.promo.refresh_from_db()
            self.assertEqual(self.promo.uses, 0)

    def test_scheduled_coupon_survives_pause_expiry_and_dispatch(self):
        payload = {"quote_id":str(self.quote.pk), "scheduled_for":(timezone.now() + timedelta(hours=1)).isoformat(),
                   "promo_code":"NEXT20", "payment_method":"SSL_DEMO", "demo_channel":"NAGAD", "demo_outcome":"SUCCESS"}
        response = self.client.post("/api/rides/schedule/", payload)
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["fare_summary"]["total_fare"], "200.00")
        self.assertEqual(self.client.post("/api/rides/schedule/", payload).status_code, 201)
        self.assertEqual(self.client.post("/api/rides/schedule/", payload | {"promo_code":""}).status_code, 409)
        reservation = ScheduledRide.objects.get(pk=response.data["id"])
        reservation.scheduled_for = timezone.now() - timedelta(seconds=1)
        reservation.save()
        self.promo.refresh_from_db()
        self.promo.is_active = False
        self.promo.expires_at = timezone.now() - timedelta(seconds=1)
        self.promo.save()
        ride = dispatch_scheduled_ride(reservation.pk)
        self.assertEqual(fare_summary(ride)["total_fare"], "200.00")
        self.assertEqual(ride.payment.amount, 200)
        self.assertIsNone(dispatch_scheduled_ride(reservation.pk))
        self.promo.refresh_from_db()
        self.assertEqual(self.promo.uses, 1)
        self.assertEqual(PromoUsage.objects.count(), 1)

    def test_revalidates_terms_at_confirmation(self):
        self.assertEqual(self.client.post("/api/rides/promos/validate/", {"code":"NEXT20", "quote_id":str(self.quote.pk)}).status_code, 200)
        self.promo.is_active = False
        self.promo.save()
        self.assertEqual(self.client.post("/api/rides/", self.payload).status_code, 400)
        self.assertFalse(Ride.objects.exists())

    def test_eligibility_start_expiry_currency_minimum_and_limits(self):
        changes = ({"starts_at":timezone.now() + timedelta(days=1)}, {"expires_at":timezone.now() - timedelta(seconds=1)},
                   {"currency":"USD"}, {"min_fare":300}, {"max_uses":0}, {"eligible_rider":self.other})
        for fields in changes:
            with self.subTest(fields=fields):
                promo = PromoCode.objects.get(pk=self.promo.pk)
                for name, value in fields.items():
                    setattr(promo, name, value)
                promo.save()
                with self.assertRaises(ValidationError):
                    validate_code(self.rider, promo.code, 250, currency="BDT")
                self.promo.save()

    def test_first_trip_and_repeat_redemption_are_rejected(self):
        ride = self.book()
        self.finish(ride)
        with self.assertRaises(ValidationError):
            validate_code(self.rider, "NEXT20", 250)
        PromoCode.objects.create(code="FIRST", discount_flat=10, first_ride_only=True)
        with self.assertRaises(ValidationError):
            validate_code(self.rider, "FIRST", 250)

    def test_wallet_visibility_claim_idempotency_and_role(self):
        PromoCode.objects.create(code="PRIVATE", discount_flat=10)
        PromoCode.objects.create(code="PERSONAL", discount_flat=10, eligible_rider=self.other, is_public=True)
        response = self.client.get("/api/rides/coupons/")
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual([p["code"] for p in response.data], ["NEXT20"])
        for _ in range(2):
            self.assertEqual(self.client.post("/api/rides/coupons/claim/", {"code":"private"}).status_code, 200)
        self.assertEqual(SavedCoupon.objects.count(), 1)
        self.assertEqual(self.client.post("/api/rides/coupons/claim/", {"code":"PERSONAL"}).status_code, 400)
        self.client.force_authenticate(self.other)
        self.assertNotIn("PRIVATE", [p["code"] for p in self.client.get("/api/rides/coupons/").data])
        self.client.force_authenticate(self.driver)
        self.assertEqual(self.client.get("/api/rides/coupons/").status_code, 403)
        self.assertEqual(self.client.post("/api/rides/coupons/claim/", {"code":"NEXT20"}).status_code, 403)


class CouponCampaignTests(APITestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="staff", email="staff@example.com", is_staff=True)
        self.client.force_login(self.user)
        self.data = {"action":"create", "code":"future25", "description":"A new journey", "discount_percent":"25",
                     "min_fare":"100", "max_discount":"75", "max_uses":"50", "is_public":"on"}

    def grant(self, *codes):
        self.user.user_permissions.add(*Permission.objects.filter(content_type__app_label="rides", codename__in=codes))

    def test_requires_explicit_permissions_and_csrf(self):
        self.assertEqual(self.client.get("/operations/coupons/").status_code, 403)
        self.grant("view_promocode")
        self.assertEqual(self.client.get("/operations/coupons/").status_code, 200)
        self.assertEqual(self.client.post("/operations/coupons/", self.data, format="multipart").status_code, 403)
        self.grant("add_promocode")
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.post("/operations/coupons/", self.data).status_code, 403)

    def test_create_pause_resume_version_and_audit(self):
        self.grant("view_promocode", "add_promocode", "change_promocode")
        self.assertEqual(self.client.post("/operations/coupons/", self.data, format="multipart").status_code, 302)
        promo = PromoCode.objects.get(code="FUTURE25")
        action = {"action":"pause", "campaign":promo.pk, "version":promo.version}
        self.assertEqual(self.client.post("/operations/coupons/", action, format="multipart").status_code, 302)
        self.assertEqual(self.client.post("/operations/coupons/", action, format="multipart").status_code, 409)
        promo.refresh_from_db()
        self.assertFalse(promo.is_active)
        self.assertEqual(self.client.post("/operations/coupons/", action | {"action":"resume", "version":promo.version}, format="multipart").status_code, 302)
        from django.contrib.admin.models import LogEntry
        self.assertEqual(LogEntry.objects.filter(object_id=str(promo.pk)).count(), 3)
        self.assertEqual(self.client.post("/operations/coupons/", action | {"campaign":"invalid"}, format="multipart").status_code, 404)

    def test_rejects_ambiguous_invalid_or_duplicate_terms(self):
        self.grant("view_promocode", "add_promocode")
        for fields in ({"discount_flat":"50"}, {"discount_percent":"101"}, {"min_fare":"-1"}, {"max_uses":"0"},
                       {"starts_at":"2030-01-02T12:00", "expires_at":"2030-01-01T12:00"},
                       {"starts_at":"2020-01-01T12:00", "expires_at":"2020-01-02T12:00"}):
            response = self.client.post("/operations/coupons/", self.data | fields, format="multipart")
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.context["form"].errors)
            self.assertFalse(PromoCode.objects.exists())
        self.client.post("/operations/coupons/", self.data, format="multipart")
        response = self.client.post("/operations/coupons/", self.data, format="multipart")
        self.assertTrue(response.context["form"].errors)
        self.assertEqual(PromoCode.objects.count(), 1)


class CouponConcurrencyTests(TransactionTestCase):
    @skipUnlessDBFeature("has_select_for_update")
    def test_last_redemption_cannot_be_overspent_by_two_riders(self):
        mock_routing(self)
        promo = PromoCode.objects.create(code="LAST", discount_flat=50, max_uses=1)
        riders = [get_user_model().objects.create_user(username=f"rider{i}", email=f"rider{i}@example.com") for i in range(2)]
        quotes = [quote_for(rider) for rider in riders]
        barrier = Barrier(2)
        def book(index):
            try:
                barrier.wait(timeout=10)
                request_ride(riders[index], quote_id=quotes[index].pk, request_id=uuid.uuid4(), payment_method="CASH", promo_code="LAST")
                return "booked"
            except ValidationError:
                return "unavailable"
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(list(pool.map(book, range(2))), ["booked", "unavailable"])
        promo.refresh_from_db()
        self.assertEqual(promo.uses, 1)
        self.assertEqual(PromoUsage.objects.count(), 1)
        self.assertEqual(Ride.objects.count(), 1)
