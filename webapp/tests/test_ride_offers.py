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
        self.data = {"origin": "Banani", "destination": "Airport",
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
