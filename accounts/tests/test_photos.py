import base64
from io import BytesIO
import uuid

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image
from rest_framework.test import APITestCase


class ProfilePhotoTests(APITestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="portrait", email="portrait@example.com")
        self.client.force_authenticate(self.user)

    def photo(self):
        data = BytesIO()
        image = Image.new("RGB", (600, 300), "#48a992")
        exif = Image.Exif()
        exif[0x010E] = "Private original metadata"
        image.save(data, format="JPEG", exif=exif)
        return SimpleUploadedFile("portrait.jpg", data.getvalue(), content_type="image/jpeg")

    def test_upload_normalizes_and_strips_metadata_and_can_be_removed(self):
        self.client.force_authenticate(None)
        self.client.force_login(self.user)
        response = self.client.post("/api/auth/photo/", {"photo": self.photo()}, format="multipart")
        self.assertEqual(response.status_code, 200)
        value = response.data["profile_photo"]
        with Image.open(BytesIO(base64.b64decode(value.split(",", 1)[1]))) as image:
            self.assertEqual(image.size, (192, 192))
            self.assertEqual(image.format, "JPEG")
            self.assertFalse(image.getexif())
        self.assertEqual(self.client.get("/api/auth/me/").data["profile_photo"], value)
        self.assertEqual(self.client.delete("/api/auth/photo/").status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.profile_photo, "")

    def test_rejects_non_images_large_files_and_direct_model_writes(self):
        for content in (b"<svg onload='alert(1)'/>", b"x" * (3 * 1024 * 1024 + 1)):
            response = self.client.post("/api/auth/photo/", {"photo": SimpleUploadedFile("test.png", content)}, format="multipart")
            self.assertEqual(response.status_code, 400)
        response = self.client.patch("/api/auth/me/", {"profile_photo": "unvalidated"}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_authentication_and_account_isolation(self):
        self.client.post("/api/auth/photo/", {"photo": self.photo()}, format="multipart")
        other = get_user_model().objects.create_user(username="other-photo", email="other-photo@example.com")
        self.client.force_authenticate(other)
        self.assertEqual(self.client.get("/api/auth/me/").data["profile_photo"], "")
        self.client.delete("/api/auth/photo/")
        self.user.refresh_from_db()
        self.assertTrue(self.user.profile_photo)
        self.client.force_authenticate(None)
        self.assertIn(self.client.post("/api/auth/photo/", {"photo": self.photo()}, format="multipart").status_code, (401, 403))

    def test_portrait_is_limited_to_assigned_trip_participants(self):
        from datetime import timedelta
        from django.utils import timezone
        from rides.models import Ride, RideQuote
        from rides.serializers import RideSerializer
        from rides.tests.test_workflow import make_driver
        driver = make_driver("portrait-driver")
        driver.profile_photo = "data:image/jpeg;base64,validated"
        driver.save(update_fields=["profile_photo"])
        quote = RideQuote.objects.create(rider=self.user, pickup_label="Pickup", destination_label="Destination",
            pickup_latitude=23.81, pickup_longitude=90.41, destination_latitude=23.79, destination_longitude=90.42,
            distance_km=3, estimated_minutes=10, fare=100, platform_fee=15,
            expires_at=timezone.now() + timedelta(minutes=10))
        ride = Ride.objects.create(rider=self.user, driver=driver, quote=quote, status="ACCEPTED", request_id=uuid.uuid4())
        self.assertEqual(RideSerializer(ride, context={"user":self.user}).data["driver"]["profile_photo"], driver.profile_photo)
        outsider = get_user_model().objects.create_user(username="outsider-photo", email="outsider-photo@example.com")
        self.assertNotIn("profile_photo", RideSerializer(ride, context={"user":outsider}).data["driver"])
        ride.status = "SEARCHING"
        self.assertNotIn("profile_photo", RideSerializer(ride, context={"user":self.user}).data["driver"])
