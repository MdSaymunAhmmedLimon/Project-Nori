from datetime import timedelta
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from rides.models import PromoCode, RideQuote, RideStop, SavedPlace, ScheduledRide


class DatabaseIntegrityTests(TestCase):
    def setUp(self):
        self.rider = get_user_model().objects.create_user(username="integrity", email="integrity@example.com")
        self.quote = RideQuote.objects.create(
            rider=self.rider, pickup_label="A", destination_label="B", pickup_latitude=23,
            pickup_longitude=90, destination_latitude=24, destination_longitude=91,
            distance_km=5, estimated_minutes=10, fare=150, platform_fee=20, currency="BDT",
            expires_at=timezone.now() + timedelta(minutes=10),
        )

    def test_bulk_insert_and_update_cannot_bypass_normalized_place_names(self):
        place = SavedPlace.objects.create(user=self.rider, label="Home", address="Dhaka", latitude=23, longitude=90)
        for label in ("HOME", " home "):
            with self.subTest(label=label), self.assertRaises(IntegrityError), transaction.atomic():
                SavedPlace.objects.bulk_create([SavedPlace(user=self.rider, label=label, address="Other", latitude=24, longitude=91)])
        other = SavedPlace.objects.create(user=self.rider, label="Work", address="Dhaka", latitude=23, longitude=90)
        with self.assertRaises(IntegrityError), transaction.atomic():
            SavedPlace.objects.filter(pk=other.pk).update(label=" home ")
        self.assertEqual(SavedPlace.objects.count(), 2)
        other_user = get_user_model().objects.create_user(username="other", email="other@example.com")
        place.pk = None
        place.user = other_user
        place.save()
        self.assertEqual(SavedPlace.objects.count(), 3)

    def test_invalid_coordinates_are_rejected_by_the_database(self):
        for latitude, longitude in ((91, 90), (-91, 90), (23, 181), (23, -181)):
            with self.subTest(latitude=latitude, longitude=longitude), self.assertRaises(IntegrityError), transaction.atomic():
                SavedPlace.objects.create(user=self.rider, label="Invalid", address="Unknown", latitude=latitude, longitude=longitude)

    def test_bulk_coupon_codes_cannot_differ_only_by_case_or_spaces(self):
        PromoCode.objects.create(code="WELCOME", discount_flat=10)
        for code in ("welcome", " WELCOME "):
            with self.subTest(code=code), self.assertRaises(IntegrityError), transaction.atomic():
                PromoCode.objects.bulk_create([PromoCode(code=code, discount_flat=20)])

    def test_quote_cannot_have_two_uncancelled_reservations(self):
        data = dict(rider=self.rider, quote=self.quote, scheduled_for=timezone.now() + timedelta(hours=1))
        booking = ScheduledRide.objects.create(**data)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ScheduledRide.objects.create(**data)
        booking.cancelled_at = timezone.now()
        booking.save(update_fields=["cancelled_at"])
        ScheduledRide.objects.create(**data)
        self.assertEqual(ScheduledRide.objects.filter(cancelled_at__isnull=True).count(), 1)

    def test_stops_have_positive_unique_positions_per_quote(self):
        data = dict(quote=self.quote, label="Stop", latitude=23, longitude=90)
        RideStop.objects.create(**data, stop_order=1)
        for position in (0, 1):
            with self.subTest(position=position), self.assertRaises(IntegrityError), transaction.atomic():
                RideStop.objects.create(**data, stop_order=position)
        RideStop.objects.create(**data, stop_order=2)

    def test_audit_command_is_read_only(self):
        output = StringIO()
        call_command("audit_integrity", stdout=output)
        self.assertIn("passed", output.getvalue())
        self.assertEqual(RideQuote.objects.count(), 1)


class IntegrityMigrationTests(TransactionTestCase):
    def test_preflight_reports_conflicts_without_removing_records(self):
        old = [("rides", "0009_coupon_wallet")]
        current = [("rides", "0010_data_integrity")]
        user = get_user_model().objects.create_user(username="legacy", email="legacy@example.com")
        executor = MigrationExecutor(connection)
        executor.migrate(old)
        historical = executor.loader.project_state(old).apps
        places = historical.get_model("rides", "SavedPlace").objects
        data = dict(user_id=user.pk, address="Private legacy address", latitude=23, longitude=90)
        original = places.create(label="Home", **data)
        duplicate = places.create(label="home", **data)
        try:
            with self.assertRaisesRegex(RuntimeError, "SavedPlace: 1 duplicate group") as error:
                MigrationExecutor(connection).migrate(current)
            self.assertEqual(places.count(), 2)
            self.assertIn(str(original.pk), str(error.exception))
            self.assertNotIn("Private legacy address", str(error.exception))
        finally:
            places.filter(pk=duplicate.pk).delete()
            MigrationExecutor(connection).migrate(current)
        self.assertTrue(SavedPlace.objects.filter(pk=original.pk).exists())
