import uuid

from django.conf import settings
from django.db import models


class Ticket(models.Model):
    class Category(models.TextChoices):
        TRIP = "TRIP", "Trip experience"
        PAYMENT = "PAYMENT", "Fare or payment"
        ACCOUNT = "ACCOUNT", "Account & access"
        OTHER = "OTHER", "Something else"

    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        IN_REVIEW = "IN_REVIEW", "In review"
        WAITING = "WAITING", "Awaiting your reply"
        RESOLVED = "RESOLVED", "Resolved"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    requester = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="support_tickets")
    request_id = models.UUIDField()
    ride = models.ForeignKey("rides.Ride", null=True, blank=True, on_delete=models.PROTECT, related_name="support_tickets")
    category = models.CharField(max_length=10, choices=Category.choices)
    subject = models.CharField(max_length=120)
    description = models.TextField(max_length=2000)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.OPEN)
    assigned_to = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="assigned_tickets")
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-updated_at", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["requester", "request_id"], name="support_request_idempotent"),
            models.CheckConstraint(condition=models.Q(status__in=["OPEN", "IN_REVIEW", "WAITING", "RESOLVED"]), name="support_valid_status"),
            models.CheckConstraint(condition=models.Q(category__in=["TRIP", "PAYMENT", "ACCOUNT", "OTHER"]), name="support_valid_category"),
        ]
        indexes = [
            models.Index(fields=["requester", "-updated_at"], name="support_owner_updated_idx"),
            models.Index(fields=["status", "updated_at"], name="support_queue_status_idx"),
            models.Index(fields=["assigned_to", "status"], name="support_assignee_idx"),
        ]

    @property
    def reference(self):
        return "NR-" + str(self.pk)[:8].upper()


class Entry(models.Model):
    class Kind(models.TextChoices):
        REPLY = "REPLY", "Reply"
        NOTE = "NOTE", "Private note"
        EVENT = "EVENT", "Activity"

    ticket = models.ForeignKey(Ticket, on_delete=models.CASCADE, related_name="entries")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    request_id = models.UUIDField(default=uuid.uuid4)
    kind = models.CharField(max_length=5, choices=Kind.choices, default=Kind.REPLY)
    from_support = models.BooleanField(default=False)
    body = models.TextField(max_length=2000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]
        constraints = [models.UniqueConstraint(fields=["ticket", "author", "request_id"], name="support_entry_idempotent")]
