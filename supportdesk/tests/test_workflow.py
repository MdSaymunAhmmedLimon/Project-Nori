import uuid
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.cache import cache
from django.test import Client
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied
from rest_framework.test import APITestCase

from notifications.models import Notification
from rides.models import Ride, RideQuote
from rides.services import Conflict
from supportdesk import services
from supportdesk.models import Entry, Ticket


class SupportWorkflowTests(APITestCase):
    def setUp(self):
        cache.clear()
        users = get_user_model().objects
        self.rider = users.create_user(username="rider", email="rider@example.com")
        self.driver = users.create_user(username="driver", email="driver@example.com", role="DRIVER")
        self.other = users.create_user(username="other", email="other@example.com")
        self.agent = users.create_user(username="agent", email="agent@example.com", is_staff=True)
        self.observer = users.create_user(username="observer", email="observer@example.com", is_staff=True)
        self.agent.user_permissions.add(*Permission.objects.filter(content_type__app_label="supportdesk", codename__in=["view_ticket", "change_ticket"]))
        self.observer.user_permissions.add(Permission.objects.get(content_type__app_label="supportdesk", codename="view_ticket"))
        quote = RideQuote.objects.create(rider=self.rider, pickup_label="Banani", destination_label="Gulshan",
            pickup_latitude="23.81", pickup_longitude="90.41", destination_latitude="23.78", destination_longitude="90.42",
            distance_km=4, estimated_minutes=12, fare=200, platform_fee=30, currency="BDT", expires_at=timezone.now()+timedelta(minutes=10))
        self.ride = Ride.objects.create(rider=self.rider, driver=self.driver, quote=quote, request_id=uuid.uuid4(), status="COMPLETED")
        self.client.force_authenticate(self.rider)
        self.payload = {"request_id": str(uuid.uuid4()), "subject": "Please review my fare", "category": "PAYMENT",
                        "description": "I would like an explanation of the final amount.", "ride_id": str(self.ride.pk)}

    def ticket(self):
        response = self.client.post("/api/support/tickets/", self.payload)
        self.assertEqual(response.status_code, 201, response.data)
        return Ticket.objects.get(pk=response.data["id"])

    def action(self, ticket, action, body="", user=None):
        ticket.refresh_from_db()
        result = services.manage_ticket(user or self.agent, ticket.pk, expected_version=ticket.version, action=action, body=body)
        ticket.refresh_from_db()
        return result

    def test_create_uses_own_trip_and_private_responses(self):
        ticket = self.ticket()
        self.assertEqual(ticket.requester, self.rider)
        response = self.client.get(f"/api/support/tickets/{ticket.pk}/")
        self.assertIn("no-store", response["Cache-Control"])
        self.assertNotIn("assigned_to", response.data)
        self.assertNotIn("requester", response.data)
        self.assertEqual(Notification.objects.get(user=self.rider).action_url, f"/support/{ticket.pk}/")

    def test_driver_can_open_request_for_own_trip(self):
        self.client.force_authenticate(self.driver)
        self.assertEqual(self.client.post("/api/support/tickets/", self.payload).status_code, 201)

    def test_trip_ownership_and_authentication_are_enforced(self):
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.post("/api/support/tickets/", self.payload).status_code, 404)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get("/api/support/tickets/").status_code, 401)
        self.assertEqual(self.client.post("/api/support/tickets/", self.payload).status_code, 401)

    def test_creation_retry_is_idempotent_and_rejects_changed_content(self):
        ticket = self.ticket()
        response = self.client.post("/api/support/tickets/", self.payload)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], str(ticket.pk))
        self.assertEqual(self.client.post("/api/support/tickets/", self.payload | {"subject": "Changed"}).status_code, 409)
        self.assertEqual(Ticket.objects.count(), 1)
        self.assertEqual(Notification.objects.count(), 1)

    def test_invalid_fields_and_oversized_input_are_rejected(self):
        for changes in ({"status": "RESOLVED"}, {"assigned_to": self.agent.pk}, {"requester": self.other.pk},
                        {"subject": " "}, {"subject": "x"*121}, {"description": "x"*2001}, {"category": "FAKE"}, {"request_id": "bad"}):
            with self.subTest(changes=changes):
                self.assertEqual(self.client.post("/api/support/tickets/", self.payload | changes).status_code, 400)
        self.assertFalse(Ticket.objects.exists())

    def test_ten_open_request_limit_is_enforced(self):
        for index in range(10):
            Ticket.objects.create(requester=self.rider, request_id=uuid.uuid4(), subject=f"Request {index}", category="OTHER", description="Help")
        self.assertEqual(self.client.post("/api/support/tickets/", self.payload).status_code, 409)

    def test_other_accounts_cannot_read_reply_or_reopen(self):
        ticket = self.ticket()
        self.client.force_authenticate(self.other)
        base = f"/api/support/tickets/{ticket.pk}/"
        self.assertEqual(self.client.get("/api/support/tickets/").data["count"], 0)
        for path in (base, base+"entries/"):
            self.assertEqual(self.client.get(path).status_code, 404)
        self.assertEqual(self.client.post(base+"entries/", {"request_id": str(uuid.uuid4()), "body": "Intrusion"}).status_code, 404)
        self.assertEqual(self.client.post(base+"reopen/", {"expected_version": 1, "body": "Intrusion"}).status_code, 404)

    def test_full_support_conversation_resolution_and_reopening(self):
        ticket = self.ticket()
        self.action(ticket, "claim")
        self.action(ticket, "review")
        self.action(ticket, "reply", "Please confirm the amount shown.")
        self.assertEqual(ticket.status, "WAITING")
        response = self.client.post(f"/api/support/tickets/{ticket.pk}/entries/", {"request_id": str(uuid.uuid4()), "body": "It shows BDT 200."})
        self.assertEqual(response.status_code, 201)
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, "IN_REVIEW")
        self.assertTrue(Notification.objects.filter(user=self.agent, title="Support reply").exists())
        self.action(ticket, "resolve", "The amount matches the fare you confirmed.")
        self.assertEqual(ticket.status, "RESOLVED")
        self.assertIsNotNone(ticket.resolved_at)
        self.assertEqual(self.client.post(f"/api/support/tickets/{ticket.pk}/entries/", {"request_id": str(uuid.uuid4()), "body": "More"}).status_code, 409)
        response = self.client.post(f"/api/support/tickets/{ticket.pk}/reopen/", {"expected_version": ticket.version, "body": "There is another detail to review."})
        self.assertEqual(response.status_code, 200)
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, "OPEN")
        self.assertIsNone(ticket.resolved_at)

    def test_private_notes_and_assignment_events_never_leak_to_requester(self):
        ticket = self.ticket()
        self.action(ticket, "claim")
        notification_count = Notification.objects.count()
        self.action(ticket, "note", "Private investigation record")
        self.assertEqual(Notification.objects.count(), notification_count)
        response = self.client.get(f"/api/support/tickets/{ticket.pk}/entries/")
        self.assertEqual(response.data["count"], 0)
        self.assertNotContains(response, "Private investigation")
        self.assertNotContains(response, self.agent.username)
        self.client.force_authenticate(None)
        self.client.force_login(self.rider)
        self.assertNotContains(self.client.get(f"/support/{ticket.pk}/"), "Private investigation")
        self.client.force_login(self.agent)
        self.assertContains(self.client.get(f"/support/queue/{ticket.pk}/"), "Private investigation record")

    def test_read_permission_does_not_grant_write_or_default_staff_access(self):
        ticket = self.ticket()
        for user in (self.rider, self.observer):
            with self.assertRaises(PermissionDenied):
                services.manage_ticket(user, ticket.pk, expected_version=1, action="claim")
        staff = get_user_model().objects.create_user(username="staff", email="staff@example.com", is_staff=True)
        self.client.force_authenticate(None)
        self.client.force_login(staff)
        self.assertEqual(self.client.get("/support/queue/").status_code, 403)
        self.client.force_login(self.observer)
        self.assertContains(self.client.get(f"/support/queue/{ticket.pk}/"), "read-only access")
        self.assertEqual(self.client.post(f"/support/queue/{ticket.pk}/", {"expected_version": 1, "action": "claim"}, format="multipart").status_code, 403)

    def test_assignment_is_exclusive_and_requires_release(self):
        ticket = self.ticket()
        self.action(ticket, "claim")
        second = get_user_model().objects.create_superuser(username="admin", email="admin@example.com", password=None)
        with self.assertRaises(Conflict):
            self.action(ticket, "claim", user=second)
        self.action(ticket, "release", user=second)
        self.action(ticket, "claim", user=second)
        self.assertEqual(ticket.assigned_to, second)
        with self.assertRaises(Conflict):
            self.action(ticket, "reply", "Cannot hijack")

    def test_stale_staff_update_rolls_back_message_and_notifications(self):
        ticket = self.ticket()
        self.action(ticket, "claim")
        stale_version = ticket.version
        services.reply(self.rider, ticket.pk, request_id=uuid.uuid4(), body="New information")
        entries = Entry.objects.count()
        notifications = Notification.objects.count()
        with self.assertRaises(Conflict):
            services.manage_ticket(self.agent, ticket.pk, expected_version=stale_version, action="resolve", body="Outdated decision")
        self.assertEqual(Entry.objects.count(), entries)
        self.assertEqual(Notification.objects.count(), notifications)
        ticket.refresh_from_db()
        self.assertNotEqual(ticket.status, "RESOLVED")

    def test_reply_retry_never_duplicates_and_conflicting_retry_fails(self):
        ticket = self.ticket()
        payload = {"request_id": str(uuid.uuid4()), "body": "Additional information"}
        url = f"/api/support/tickets/{ticket.pk}/entries/"
        self.assertEqual(self.client.post(url, payload).status_code, 201)
        self.assertEqual(self.client.post(url, payload).status_code, 200)
        self.assertEqual(self.client.post(url, payload | {"body": "Different"}).status_code, 409)
        self.assertEqual(Entry.objects.filter(kind="REPLY").count(), 1)

    def test_resolution_requires_public_explanation(self):
        ticket = self.ticket()
        self.action(ticket, "claim")
        from rest_framework.exceptions import ValidationError
        with self.assertRaises(ValidationError):
            self.action(ticket, "resolve", " ")
        self.assertNotEqual(Ticket.objects.get(pk=ticket.pk).status, "RESOLVED")

    def test_web_pages_render_search_filters_and_escape_messages(self):
        ticket = self.ticket()
        services.reply(self.rider, ticket.pk, request_id=uuid.uuid4(), body='<script>alert("x")</script>')
        self.client.force_authenticate(None)
        self.client.force_login(self.rider)
        for path in ("/support/", "/support/requests/", "/support/new/", f"/support/{ticket.pk}/"):
            self.assertEqual(self.client.get(path).status_code, 200, path)
        response = self.client.get(f"/support/{ticket.pk}/")
        self.assertContains(response, "&lt;script&gt;")
        self.assertNotContains(response, '<script>alert("x")</script>')
        self.assertContains(self.client.get("/support/?q=zzznomatch"), "No matching answers")
        self.assertContains(self.client.get("/support/?q=wallet"), "How demo wallet payments work")
        self.assertNotContains(self.client.get("/support/requests/?status=RESOLVED"), ticket.subject)
        self.client.force_login(self.agent)
        self.assertContains(self.client.get("/support/queue/?assigned=unassigned"), ticket.subject)
        self.action(ticket, "claim")
        self.assertNotContains(self.client.get("/support/queue/?assigned=unassigned"), ticket.subject)
        self.assertContains(self.client.get("/support/queue/?assigned=mine"), ticket.subject)

    def test_web_stale_update_keeps_draft_and_shows_current_revision(self):
        ticket = self.ticket()
        self.action(ticket, "claim")
        version = ticket.version
        services.reply(self.rider, ticket.pk, request_id=uuid.uuid4(), body="Important new detail")
        self.client.force_authenticate(None)
        self.client.force_login(self.agent)
        response = self.client.post(f"/support/queue/{ticket.pk}/", {"expected_version": version, "action": "reply", "body": "My unsent draft"}, format="multipart")
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "My unsent draft", status_code=400)
        self.assertContains(response, "Important new detail", status_code=400)
        self.assertFalse(Entry.objects.filter(body="My unsent draft").exists())

    def test_browser_reply_racing_resolution_preserves_draft_for_reopen(self):
        ticket = self.ticket()
        self.action(ticket, "claim")
        self.action(ticket, "resolve", "Resolved while the customer was composing.")
        self.client.force_authenticate(None)
        self.client.force_login(self.rider)
        response = self.client.post(f"/support/{ticket.pk}/", {"action": "reply", "request_id": uuid.uuid4(), "body": "My new detail"}, format="multipart")
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "My new detail", status_code=400)
        self.assertEqual(response.context["form"]["expected_version"].value(), ticket.version)

    def test_browser_rate_limit_retains_unsent_draft(self):
        ticket = self.ticket()
        self.client.force_authenticate(None)
        self.client.force_login(self.rider)
        cache.set(f"support-write:{self.rider.pk}", 30, timeout=60)
        response = self.client.post(f"/support/{ticket.pk}/", {"action": "reply", "request_id": uuid.uuid4(), "body": "Save my draft"}, format="multipart")
        self.assertContains(response, "Save my draft", status_code=429)
        self.assertFalse(Entry.objects.filter(body="Save my draft").exists())

    def test_resolved_request_keeps_a_stale_staff_draft_visible(self):
        ticket = self.ticket()
        self.action(ticket, "claim")
        version = ticket.version
        self.action(ticket, "resolve", "Resolution in another tab")
        self.client.force_authenticate(None)
        self.client.force_login(self.agent)
        response = self.client.post(f"/support/queue/{ticket.pk}/", {"expected_version": version, "action": "reply", "body": "Keep this unsent text"}, format="multipart")
        self.assertContains(response, "Keep this unsent text", status_code=400)
        self.assertContains(response, "no further staff changes", status_code=400)
        self.assertFalse(Entry.objects.filter(body="Keep this unsent text").exists())

    def test_csrf_protects_browser_mutations(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.rider)
        self.assertEqual(client.post("/support/new/", {}).status_code, 403)
        self.assertEqual(client.post("/api/support/tickets/", self.payload, content_type="application/json").status_code, 403)

    def test_entry_pages_exclude_notes_from_total_and_results(self):
        ticket = self.ticket()
        Entry.objects.bulk_create([Entry(ticket=ticket, author=self.rider, body=f"Reply {i}") for i in range(22)])
        Entry.objects.bulk_create([Entry(ticket=ticket, author=self.agent, body="Hidden", kind="NOTE") for _ in range(8)])
        response = self.client.get(f"/api/support/tickets/{ticket.pk}/entries/")
        self.assertEqual(response.data["count"], 22)
        self.assertEqual(len(response.data["results"]), 20)
        self.assertNotContains(response, "Hidden")
        self.assertEqual(len(self.client.get(f"/api/support/tickets/{ticket.pk}/entries/?page=2").data["results"]), 2)
