import uuid
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.test import APITestCase

from rides.models import Ride, RideOffer, RideQuote, RiderPreferences, ScheduledRide
from rides.serializers import RideSerializer
from rides.services import dispatch_scheduled_ride, request_ride
from rides.tests.routing_fixtures import mock_routing
from rides.tests.test_workflow import make_driver


class RidePreferenceTests(APITestCase):
    def setUp(self):
        cache.clear()
        mock_routing(self)
        self.rider = get_user_model().objects.create_user(username="rider", email="rider@example.com")
        self.other = get_user_model().objects.create_user(username="other", email="other@example.com")
        self.driver = make_driver("driver")
        self.other_driver = make_driver("other_driver")
        self.client.force_authenticate(self.rider)
        self.quote = RideQuote.objects.create(
            rider=self.rider, pickup_label="Banani", destination_label="Gulshan",
            pickup_latitude="23.810300", pickup_longitude="90.412500",
            destination_latitude="23.780600", destination_longitude="90.419300",
            distance_km="5.00", estimated_minutes=20, fare="250.00", platform_fee="37.50",
            currency="BDT", expires_at=timezone.now() + timedelta(minutes=10),
        )
        self.payload = {"quote_id": str(self.quote.pk), "payment_method": "CASH", "request_id": str(uuid.uuid4())}
        self.prefs = {"quiet_ride": True, "help_with_luggage": True, "pickup_note": "Beside the main gate"}
        self.empty = {"quiet_ride": False, "help_with_luggage": False, "pickup_note": ""}

    def book(self, **changes):
        response = self.client.post("/api/rides/", self.payload | changes, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        return response.data

    def save_defaults(self, **changes):
        response = self.client.put("/api/rides/preferences/", changes, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        return response

    def test_defaults_are_private_and_reads_do_not_create_records(self):
        response = self.client.get("/api/rides/preferences/")
        self.assertEqual(response.data, {"quiet_ride": False, "help_with_luggage": False})
        self.assertIn("no-store", response["Cache-Control"])
        self.assertFalse(RiderPreferences.objects.exists())
        self.save_defaults(quiet_ride=True)
        self.client.force_authenticate(self.other)
        self.assertFalse(self.client.get("/api/rides/preferences/").data["quiet_ride"])
        self.assertEqual(self.client.put("/api/rides/preferences/", {"rider": self.rider.pk}, format="json").status_code, 400)

    def test_preferences_require_authenticated_rider(self):
        for user, status in ((None, 401), (self.driver, 403)):
            self.client.force_authenticate(user)
            self.assertEqual(self.client.get("/api/rides/preferences/").status_code, status)
            self.assertEqual(self.client.put("/api/rides/preferences/", {}, format="json").status_code, status)

    def test_saving_and_clearing_defaults_does_not_change_booked_trip(self):
        self.save_defaults(quiet_ride=True, help_with_luggage=True)
        ride = self.book()
        self.assertEqual(ride["ride_preferences"], self.prefs | {"pickup_note": ""})
        self.save_defaults()
        self.assertEqual(self.client.get("/api/rides/preferences/").data, {"quiet_ride": False, "help_with_luggage": False})
        self.assertTrue(Ride.objects.get(pk=ride["id"]).ride_preferences["quiet_ride"])

    def test_explicit_empty_preferences_override_saved_defaults(self):
        self.save_defaults(quiet_ride=True)
        ride = self.book(ride_preferences={})
        self.assertEqual(ride["ride_preferences"], self.empty)

    def test_notes_are_trimmed_bounded_and_not_saved_to_defaults(self):
        ride = self.book(ride_preferences=self.prefs | {"pickup_note": "  Meet at gate 2\nnear the cafe  "})
        self.assertEqual(ride["ride_preferences"]["pickup_note"], "Meet at gate 2\nnear the cafe")
        self.assertFalse(RiderPreferences.objects.exists())
        self.assertEqual(ride["quote"]["fare"], "250.00")

    def test_invalid_preferences_never_create_a_ride(self):
        for prefs in (None, [], "quiet", {"pickup_note": "x" * 301}, {"pickup_note": None},
                      {"quiet_ride": "false"}, {"quiet_ride": 1}, {"help_with_luggage": {}}, {"unknown": True}):
            with self.subTest(prefs=prefs):
                response = self.client.post("/api/rides/", self.payload | {"ride_preferences": prefs}, format="json")
                self.assertEqual(response.status_code, 400, response.data)
        self.assertFalse(Ride.objects.exists())

    def test_defaults_reject_notes_and_invalid_boolean_values(self):
        for value in ({"pickup_note": "Do not save this"}, {"quiet_ride": "yes"}, {"help_with_luggage": None}, []):
            self.assertEqual(self.client.put("/api/rides/preferences/", value, format="json").status_code, 400)
        self.assertFalse(RiderPreferences.objects.exists())

    def test_service_validates_preferences_without_api_serializer(self):
        with self.assertRaises(ValidationError):
            request_ride(self.rider, quote_id=self.quote.pk, request_id=uuid.uuid4(), payment_method="CASH", ride_preferences={"quiet_ride": "false"})
        self.assertFalse(Ride.objects.exists())

    def test_retry_keeps_snapshot_and_conflicting_preferences_return_conflict(self):
        ride = self.book(ride_preferences=self.prefs)
        same = self.client.post("/api/rides/", self.payload | {"ride_preferences": self.prefs}, format="json")
        self.assertEqual(same.status_code, 200)
        self.assertEqual(same.data["id"], ride["id"])
        self.save_defaults()
        omitted = self.client.post("/api/rides/", self.payload, format="json")
        self.assertEqual(omitted.data["ride_preferences"], self.prefs)
        changed = self.client.post("/api/rides/", self.payload | {"ride_preferences": {}}, format="json")
        self.assertEqual(changed.status_code, 409)
        self.assertEqual(Ride.objects.count(), 1)

    def test_only_assigned_driver_sees_preferences_during_active_trip(self):
        ride = self.book(ride_preferences=self.prefs)
        url = f'/api/rides/{ride["id"]}/'
        self.client.force_authenticate(self.driver)
        offers = self.client.get("/api/rides/offers/")
        self.assertNotContains(offers, self.prefs["pickup_note"])
        self.assertEqual(self.client.get(url).status_code, 404)
        offer = RideOffer.objects.get(ride_id=ride["id"], driver=self.driver)
        accepted = self.client.post(f"/api/rides/offers/{offer.pk}/accept/", {})
        self.assertEqual(accepted.data["ride_preferences"], self.prefs)
        self.client.force_authenticate(self.other_driver)
        self.assertEqual(self.client.get(url).status_code, 404)
        model = Ride.objects.get(pk=ride["id"])
        self.assertEqual(RideSerializer(model, context={"user": self.other_driver}).data["ride_preferences"], {})
        for status in ("IN_PROGRESS", "COMPLETED", "CANCELLED"):
            Ride.objects.filter(pk=model.pk).update(status=status)
            self.client.force_authenticate(self.driver)
            self.assertEqual(self.client.get(url).data["ride_preferences"], self.prefs if status == "IN_PROGRESS" else {})
        self.client.force_authenticate(self.rider)
        self.assertEqual(self.client.get(url).data["ride_preferences"], self.prefs)

    def test_public_share_does_not_expose_preferences(self):
        ride = self.book(ride_preferences=self.prefs)
        share = self.client.post(f'/api/rides/{ride["id"]}/share/', {}).data
        self.client.force_authenticate(None)
        response = self.client.get(f'/api/rides/shared/{share["token"]}/')
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("ride_preferences", response.data)
        self.assertNotContains(response, self.prefs["pickup_note"])

    def reservation(self, preferences):
        payload = {"quote_id": str(self.quote.pk), "payment_method": "CASH",
                   "scheduled_for": (timezone.now() + timedelta(hours=1)).isoformat(), "ride_preferences": preferences}
        response = self.client.post("/api/rides/schedule/", payload, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        return ScheduledRide.objects.get(pk=response.data["id"]), payload

    def test_scheduled_snapshot_survives_defaults_changes_reschedule_and_dispatch(self):
        reservation, _ = self.reservation(self.prefs)
        self.save_defaults()
        response = self.client.patch(f"/api/rides/schedule/{reservation.pk}/", {"scheduled_for": (timezone.now() + timedelta(hours=2)).isoformat()}, format="json")
        self.assertEqual(response.data["ride_preferences"], self.prefs)
        ScheduledRide.objects.filter(pk=reservation.pk).update(scheduled_for=timezone.now() - timedelta(seconds=1))
        RideQuote.objects.filter(pk=self.quote.pk).update(expires_at=timezone.now() - timedelta(minutes=1))
        ride = dispatch_scheduled_ride(reservation.pk)
        self.assertEqual(ride.ride_preferences, self.prefs)
        self.assertEqual(str(ride.quote.fare), self.quote.fare)
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get("/api/rides/schedule/").data["count"], 0)

    def test_scheduled_retry_rejects_changed_preferences(self):
        _, payload = self.reservation(self.prefs)
        self.assertEqual(self.client.post("/api/rides/schedule/", payload, format="json").status_code, 201)
        self.assertEqual(self.client.post("/api/rides/schedule/", payload | {"ride_preferences": {}}, format="json").status_code, 409)
        self.assertEqual(ScheduledRide.objects.count(), 1)

    def test_legacy_reservation_does_not_pick_up_new_defaults_at_dispatch(self):
        reservation = ScheduledRide.objects.create(rider=self.rider, quote=self.quote, payment_method="CASH", scheduled_for=timezone.now())
        self.save_defaults(quiet_ride=True)
        self.assertEqual(dispatch_scheduled_ride(reservation.pk).ride_preferences, self.empty)
