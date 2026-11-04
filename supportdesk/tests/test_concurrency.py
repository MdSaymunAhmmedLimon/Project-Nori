import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.contrib.auth import get_user_model
from django.db import connections
from django.test import TransactionTestCase, skipUnlessDBFeature

from rides.services import Conflict
from supportdesk import services
from supportdesk.models import Entry, Ticket


class SupportConcurrencyTests(TransactionTestCase):
    def setUp(self):
        users = get_user_model().objects
        self.owner = users.create_user(username="owner", email="owner@example.com")
        self.first = users.create_superuser(username="agent1", email="agent1@example.com", password=None)
        self.second = users.create_superuser(username="agent2", email="agent2@example.com", password=None)

    def race(self, tasks):
        barrier = Barrier(len(tasks))
        def run(task):
            try:
                barrier.wait(timeout=10)
                task()
                return "ok"
            except Conflict:
                return "conflict"
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=len(tasks)) as pool:
            return list(pool.map(run, tasks))

    @skipUnlessDBFeature("has_select_for_update")
    def test_duplicate_creates_produce_one_ticket(self):
        payload = {"request_id": uuid.uuid4(), "subject": "Help", "category": "OTHER", "description": "Please help"}
        self.assertEqual(self.race([lambda: services.create_ticket(self.owner, **payload)]*2), ["ok", "ok"])
        self.assertEqual(Ticket.objects.count(), 1)

    @skipUnlessDBFeature("has_select_for_update")
    def test_two_agents_cannot_claim_same_revision(self):
        ticket, _ = services.create_ticket(self.owner, request_id=uuid.uuid4(), subject="Help", category="OTHER", description="Please help")
        results = self.race([lambda: services.manage_ticket(self.first, ticket.pk, expected_version=1, action="claim"),
                             lambda: services.manage_ticket(self.second, ticket.pk, expected_version=1, action="claim")])
        self.assertCountEqual(results, ["ok", "conflict"])
        self.assertEqual(Entry.objects.count(), 1)

    @skipUnlessDBFeature("has_select_for_update")
    def test_reply_and_resolution_never_lose_a_customer_message(self):
        ticket, _ = services.create_ticket(self.owner, request_id=uuid.uuid4(), subject="Help", category="OTHER", description="Please help")
        services.manage_ticket(self.first, ticket.pk, expected_version=1, action="claim")
        results = self.race([lambda: services.reply(self.owner, ticket.pk, request_id=uuid.uuid4(), body="New information"),
                             lambda: services.manage_ticket(self.first, ticket.pk, expected_version=2, action="resolve", body="Resolution")])
        self.assertCountEqual(results, ["ok", "conflict"])
        ticket.refresh_from_db()
        if ticket.status == "RESOLVED":
            self.assertFalse(Entry.objects.filter(body="New information").exists())
        else:
            self.assertTrue(Entry.objects.filter(body="New information").exists())
            self.assertFalse(Entry.objects.filter(body="Resolution").exists())
