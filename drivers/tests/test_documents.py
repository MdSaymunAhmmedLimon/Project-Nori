"""Uploads must remain private and durable with no writable application disk."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.conf import settings
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from django.test import override_settings
from rest_framework.test import APITestCase

from drivers.admin import DriverDocumentAdmin, DriverDocumentAdminForm
from drivers.documents import MAX_DOCUMENT_BYTES
from drivers.models import DriverDocument
from rides.tests.test_workflow import make_driver


class PrivateDocumentTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.driver = make_driver("document-driver")
        cls.other = make_driver("other-document-driver")
        cls.staff = get_user_model().objects.create_superuser(
            username="document-reviewer", email="reviewer@example.com",
        )

    def setUp(self):
        cache.clear()
        self.client.force_authenticate(self.driver)

    def upload(self, content=b"%PDF-1.4\nprivate document", name="license.pdf"):
        return self.client.post("/api/drivers/documents/", {
            "doc_type": "LICENSE_FRONT",
            "file": SimpleUploadedFile(name, content, content_type="application/pdf"),
        }, format="multipart")

    def test_upload_download_and_replacement_need_no_filesystem(self):
        with patch("django.core.files.storage.FileSystemStorage._save", side_effect=AssertionError("Read-only disk")):
            response = self.upload()
            self.assertEqual(response.status_code, 201, response.data)
            pk = response.data["id"]
            url = response.data["file"]
            self.assertEqual(url, f"/api/drivers/documents/{pk}/file/")
            download = self.client.get(url)
            self.assertEqual(download.status_code, 200)
            self.assertEqual(b"".join(download.streaming_content), b"%PDF-1.4\nprivate document")
            self.assertIn("attachment", download["Content-Disposition"])
            self.assertIn("no-store", download["Cache-Control"])
            self.assertEqual(download["X-Content-Type-Options"], "nosniff")
            # Exhausting the test client's stream already closes the response.
            # Closing it twice emits request_finished outside the client's
            # connection guard and breaks PostgreSQL's test transaction.
            self.assertTrue(download.closed)
            replaced = self.upload(b"%PDF-1.4\nreplacement")
            self.assertEqual(replaced.data["id"], pk)
            self.assertEqual(DriverDocument.objects.count(), 1)
            self.assertEqual(bytes(DriverDocument.objects.get(pk=pk).content), b"%PDF-1.4\nreplacement")

    def test_owner_and_authorized_staff_only_can_download(self):
        uploaded = self.upload().data
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(uploaded["file"]).status_code, 404)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(uploaded["file"]).status_code, 401)
        self.client.force_login(self.staff)
        response = self.client.get(f"/operations/documents/{uploaded['id']}/file/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"private document", b"".join(response.streaming_content))
        self.assertTrue(response.closed)

    def test_invalid_upload_does_not_reset_approval_or_create_documents(self):
        for name, content in (("large.pdf", b"x" * (MAX_DOCUMENT_BYTES + 1)), ("script.html", b"<script>"), ("empty.pdf", b"")):
            with self.subTest(name=name):
                response = self.upload(content, name)
                self.assertEqual(response.status_code, 400)
        self.assertFalse(DriverDocument.objects.exists())
        self.driver.driver_profile.refresh_from_db()
        self.assertEqual(self.driver.driver_profile.verification_status, "APPROVED")

    def test_document_lists_defer_binary_content(self):
        self.upload()
        document = DriverDocument.objects.get()
        self.assertIn("content", document.get_deferred_fields())
        response = self.client.get("/api/drivers/documents/")
        self.assertNotIn("content", response.data["results"][0])
        self.assertNotIn("private document", str(response.data))

    def test_filename_fits_existing_database_column(self):
        response = self.upload(name="x" * 95 + ".pdf")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertLessEqual(len(DriverDocument.objects.get().file.name), 100)

    def test_replacement_rolls_back_with_the_transaction(self):
        document = DriverDocument.objects.get(pk=self.upload().data["id"])
        with self.assertRaises(RuntimeError), transaction.atomic():
            document.file = SimpleUploadedFile("new.pdf", b"replacement")
            document.save(update_fields=["file"])
            raise RuntimeError("Rollback")
        document.refresh_from_db()
        self.assertEqual(bytes(document.content), b"%PDF-1.4\nprivate document")

    def test_legacy_files_remain_downloadable_when_present(self):
        with TemporaryDirectory(dir=settings.BASE_DIR / ".venv") as directory, override_settings(MEDIA_ROOT=directory):
            Path(directory, "legacy.pdf").write_bytes(b"legacy private file")
            document = DriverDocument.objects.create(driver=self.driver.driver_profile, doc_type="OTHER", file="legacy.pdf")
            response = self.client.get(f"/api/drivers/documents/{document.pk}/file/")
            self.assertEqual(b"".join(response.streaming_content), b"legacy private file")
            self.assertTrue(response.closed)

    def test_admin_download_uses_protected_operations_endpoint(self):
        document = DriverDocument.objects.get(pk=self.upload().data["id"])
        model_admin = DriverDocumentAdmin(DriverDocument, admin.site)
        self.assertIn(f"/operations/documents/{document.pk}/file/", model_admin.download_file(document))
        widget = DriverDocumentAdminForm().fields["file"].widget
        self.assertNotIn("/media/", widget.render("file", document.file))

    def test_admin_uploads_use_the_same_limits_and_durable_storage(self):
        form_data = {"driver": self.driver.driver_profile.pk, "doc_type": "OTHER", "review_status": "PENDING"}
        form = DriverDocumentAdminForm(form_data, {"file": SimpleUploadedFile("admin.pdf", b"admin upload")})
        self.assertTrue(form.is_valid(), form.errors)
        with patch("django.core.files.storage.FileSystemStorage._save", side_effect=AssertionError("Read-only disk")):
            document = form.save()
        self.assertEqual(bytes(document.content), b"admin upload")
        invalid = DriverDocumentAdminForm(form_data, {"file": SimpleUploadedFile("admin.html", b"invalid")})
        self.assertFalse(invalid.is_valid())
        self.assertIn("file", invalid.errors)

    @override_settings(DEBUG=True)
    def test_documents_have_no_public_media_route_even_in_development(self):
        document = DriverDocument.objects.get(pk=self.upload().data["id"])
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get("/media/" + document.file.name).status_code, 404)
