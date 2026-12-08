from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from accounts.models import User
from drivers.models import DriverProfile
from rides.models import DriverRideOffer, SavedPlace


class RideOfferTests(TestCase):
    def setUp(self):
        self.driver = User.objects.create_user("driver", "driver@example.test", role="DRIVER")
        self.rider = User.objects.create_user("rider", "rider@example.test")
        self.profile = DriverProfile.objects.create(
            user=self.driver, license_number="L123", verification_status="APPROVED",
            license_expiry_date=timezone.localdate() + timedelta(days=20),
        )
        self.data = {"fare": "250.00", "origin_lat": "23.793700", "origin_lon": "90.404300",
                     "destination_lat": "23.843300", "destination_lon": "90.397800", "origin": "Banani", "destination": "Airport",
                     "departure": (timezone.now() + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")}

    def test_driver_posts_and_rider_sees_saved_matches_first(self):
        self.client.force_login(self.driver)
        self.assertEqual(self.client.post("/app/", self.data).status_code, 302)
        DriverRideOffer.objects.create(driver=self.driver, origin="Station", destination="Market",
                                      departure=timezone.now() + timedelta(hours=2))
        DriverRideOffer.objects.create(driver=self.driver, origin="Expired", destination="Market",
                                      departure=timezone.now() - timedelta(minutes=2))
        SavedPlace.objects.create(user=self.rider, label="Work", address="BANANI", latitude=23, longitude=90)
        self.client.force_login(self.rider)
        page = self.client.get("/app/")
        self.assertContains(page, "Your saved place")
        self.assertNotContains(page, "Expired")
        self.assertEqual([o.origin for o in page.context["offers"]], ["Banani", "Station"])

    def test_permission_and_route_validation(self):
        self.client.force_login(self.rider)
        self.assertEqual(self.client.post("/app/", self.data).status_code, 403)
        self.client.force_login(self.driver)
        response = self.client.post("/app/", {**self.data, "destination": "banani", "departure": "2020-01-01T12:00"})
        self.assertContains(response, "Choose a future departure")
        self.assertContains(response, "different from the starting point")
        self.profile.verification_status = "PENDING"
        self.profile.save()
        self.assertEqual(self.client.post("/app/", self.data).status_code, 403)
        self.assertFalse(DriverRideOffer.objects.exists())

    def test_confirm_offer_once_at_posted_fare(self):
        from rides.tests.routing_fixtures import mock_routing
        from rides.models import Ride
        mock_routing(self)
        self.client.force_login(self.driver)
        self.assertFalse(self.client.post("/app/", {**self.data, "fare": ""}).context["offer_form"].is_valid())
        self.client.post("/app/", self.data)
        offer = DriverRideOffer.objects.get()
        self.client.force_login(self.rider)
        invoice_url = f"/app/offers/{offer.pk}/invoice/"
        self.assertContains(self.client.get(invoice_url, {"method": "WALLET"}), "Unpaid fare invoice")
        self.assertContains(self.client.get(invoice_url, {"method": "CASH"}), "Unpaid fare invoice")
        response = self.client.post("/app/", {"confirm_offer": offer.pk, "method": "WALLET", "reviewed_fare": "249.00"})
        self.assertContains(response, "Review the updated offer")
        self.assertFalse(Ride.objects.exists())
        fields = {"confirm_offer": offer.pk, "method": "SSL_DEMO", "channel": "BKASH"}
        for outcome in ("CANCELLED", "FAILED", ""):
            response = self.client.post("/app/", {**fields, "demo_outcome": outcome}, HTTP_ACCEPT="application/json")
            self.assertEqual(response.status_code, 400)
            self.assertFalse(Ride.objects.exists())
        for _ in range(2):
            response = self.client.post("/app/", {**fields, "demo_outcome": "SUCCESS"})
            self.assertEqual(response.status_code, 302)
        ride = Ride.objects.get(driver=self.driver, rider=self.rider)
        self.assertEqual(ride.status, "ACCEPTED")
        self.assertEqual(ride.payment.platform_fee, 50)
        self.assertEqual(ride.payment.driver_share, 200)
        self.assertEqual(ride.payment.vat_share, 37.5)
        self.assertEqual(len(self.client.get("/app/").context["offers"]), 0)

    def test_own_offer_management_and_cancellation(self):
        self.client.force_login(self.driver)
        self.client.post("/app/", self.data)
        offer = DriverRideOffer.objects.get()
        url = f"/app/offers/{offer.pk}/manage/"
        stranger = User.objects.create_user("otherdriver", "other@example.test", role="DRIVER")
        self.client.force_login(stranger)
        self.assertEqual(self.client.post(url, {"action": "delete"}).status_code, 404)
        self.client.force_login(self.driver)
        self.assertEqual(self.client.post(url, {**self.data, "fare": "275", "action": "edit"}).status_code, 302)
        offer.refresh_from_db()
        self.assertEqual(offer.fare, 275)
        self.assertEqual(self.client.post(url, {"action": "cancel"}).status_code, 302)
        self.client.force_login(self.rider)
        self.assertFalse(self.client.get("/app/").context["offers"])
        self.assertContains(self.client.post("/app/", {"confirm_offer": offer.pk, "method": "CASH"}), "no longer available")
        self.client.force_login(self.driver)
        self.assertEqual(self.client.post(url, {"action": "delete"}).status_code, 302)
        self.assertFalse(DriverRideOffer.objects.exists())
