"""All ticket writes share a locked, versioned and auditable workflow."""
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from notifications.services import notify
from rides.models import Ride
from rides.services import Conflict

from .models import Entry, Ticket


def can_manage(user):
    return user.is_authenticated and user.is_active and user.has_perm("supportdesk.change_ticket") and user.has_perm("supportdesk.view_ticket")


def require_manager(user):
    if not can_manage(user):
        raise PermissionDenied("Your account needs permission to view and manage support requests.")


def clean_text(value, field, limit):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
        raise ValidationError({field: f"Use 1 to {limit} characters."})
    return value.strip()


def update_ticket(ticket):
    ticket.version += 1
    ticket.save(update_fields=["status", "assigned_to", "resolved_at", "version", "updated_at"])


def notify_requester(ticket):
    notify(ticket.requester_id, f"There is an update on support request {ticket.reference}.",
           title="Support update", action_url=f"/support/{ticket.pk}/")


def notify_assignee(ticket):
    if ticket.assigned_to and ticket.assigned_to_id != ticket.requester_id and can_manage(ticket.assigned_to):
        notify(ticket.assigned_to_id, f"A customer replied to {ticket.reference}.",
               title="Support reply", action_url=f"/support/queue/{ticket.pk}/")


@transaction.atomic
def create_ticket(user, *, request_id, subject, category, description, ride_id=None):
    if not user.is_authenticated or not user.is_active:
        raise PermissionDenied
    subject = clean_text(subject, "subject", 120)
    description = clean_text(description, "description", 2000)
    if category not in Ticket.Category.values:
        raise ValidationError({"category": "Choose a valid category."})
    # Serialize the request limit without blocking unrelated foreign-key writes.
    get_user_model().objects.select_for_update(no_key=True).get(pk=user.pk)
    existing = Ticket.objects.filter(requester=user, request_id=request_id).first()
    if existing:
        if (existing.subject, existing.category, existing.description, existing.ride_id) != (subject, category, description, ride_id):
            raise Conflict("This submission was already used for different request details.")
        return existing, False
    if ride_id and not Ride.objects.filter(Q(rider=user) | Q(driver=user), pk=ride_id).exists():
        raise NotFound("Trip not found.")
    if Ticket.objects.filter(requester=user).exclude(status=Ticket.Status.RESOLVED).count() >= 10:
        raise Conflict("You have 10 open requests. Reply to an existing request before opening another.")
    ticket = Ticket.objects.create(requester=user, request_id=request_id, subject=subject, category=category,
                                   description=description, ride_id=ride_id)
    notify(ticket.requester_id, f"Support request {ticket.reference} has been received. Follow its progress in Help & support.",
           title="Request received", action_url=f"/support/{ticket.pk}/")
    return ticket, True


@transaction.atomic
def reply(user, ticket_id, *, request_id, body):
    body = clean_text(body, "body", 2000)
    ticket = Ticket.objects.select_for_update().filter(pk=ticket_id, requester=user).first()
    if not ticket:
        raise NotFound("Request not found.")
    existing = Entry.objects.filter(ticket=ticket, author=user, request_id=request_id).first()
    if existing:
        if existing.body != body or existing.kind != Entry.Kind.REPLY or existing.from_support:
            raise Conflict("This submission was already used for a different reply.")
        return ticket, False
    if ticket.status == Ticket.Status.RESOLVED:
        raise Conflict("Reopen this request before adding another reply.")
    Entry.objects.create(ticket=ticket, author=user, request_id=request_id, body=body)
    if ticket.status == Ticket.Status.WAITING:
        ticket.status = Ticket.Status.IN_REVIEW
    update_ticket(ticket)
    notify_assignee(ticket)
    return ticket, True


@transaction.atomic
def reopen(user, ticket_id, *, expected_version, body):
    body = clean_text(body, "body", 2000)
    get_user_model().objects.select_for_update(no_key=True).get(pk=user.pk)
    ticket = Ticket.objects.select_for_update().filter(pk=ticket_id, requester=user).first()
    if not ticket:
        raise NotFound("Request not found.")
    if ticket.version != expected_version:
        raise Conflict("This request changed. Reload it before trying again.")
    if ticket.status != Ticket.Status.RESOLVED:
        raise Conflict("Only a resolved request can be reopened.")
    if Ticket.objects.filter(requester=user).exclude(status=Ticket.Status.RESOLVED).count() >= 10:
        raise Conflict("You have 10 open requests. Continue an existing conversation before reopening this request.")
    ticket.status, ticket.resolved_at = Ticket.Status.OPEN, None
    Entry.objects.create(ticket=ticket, author=user, body=body)
    Entry.objects.create(ticket=ticket, author=user, kind=Entry.Kind.EVENT, body="Request reopened.")
    update_ticket(ticket)
    notify_assignee(ticket)
    return ticket


@transaction.atomic
def manage_ticket(user, ticket_id, *, expected_version, action, body=""):
    require_manager(user)
    # No nullable joins on a PostgreSQL FOR UPDATE query.
    ticket = Ticket.objects.select_for_update().filter(pk=ticket_id).first()
    if not ticket:
        raise NotFound("Request not found.")
    if ticket.version != expected_version:
        raise Conflict("This request changed since you opened it. Reload to review the latest replies before updating.")
    actions = {"claim", "release", "review", "reply", "note", "resolve"}
    if action not in actions:
        raise ValidationError({"action": "Choose a valid action."})
    if ticket.status == Ticket.Status.RESOLVED:
        raise Conflict("This request is resolved. The requester can reopen it if more help is needed.")
    if action in {"reply", "note", "resolve"}:
        body = clean_text(body, "body", 2000)
    public_update = False
    event = ""
    if action == "claim":
        if ticket.assigned_to_id and ticket.assigned_to_id != user.pk:
            raise Conflict("Another teammate is assigned. Ask them to release the request first.")
        if ticket.assigned_to_id == user.pk:
            return ticket
        ticket.assigned_to = user
        event = "Assigned to " + user.username + "."
    elif action == "release":
        if ticket.assigned_to_id != user.pk and not user.is_superuser:
            raise PermissionDenied("Only the assignee or an administrator can release this request.")
        if ticket.assigned_to_id is None:
            return ticket
        ticket.assigned_to = None
        event = "Assignment released."
    else:
        if ticket.assigned_to_id != user.pk:
            raise Conflict("Assign this request to yourself before updating it.")
        if action == "review":
            ticket.status = Ticket.Status.IN_REVIEW
            event, public_update = "Support is reviewing your request.", True
        elif action == "note":
            Entry.objects.create(ticket=ticket, author=user, kind=Entry.Kind.NOTE, from_support=True, body=body)
        else:
            Entry.objects.create(ticket=ticket, author=user, from_support=True, body=body)
            ticket.status = Ticket.Status.RESOLVED if action == "resolve" else Ticket.Status.WAITING
            ticket.resolved_at = timezone.now() if action == "resolve" else None
            event = "Request resolved." if action == "resolve" else "Support is waiting for your reply."
            public_update = True
    if event:
        Entry.objects.create(ticket=ticket, author=user, from_support=True,
                             kind=Entry.Kind.EVENT if public_update else Entry.Kind.NOTE, body=event)
    update_ticket(ticket)
    if public_update:
        notify_requester(ticket)
    return ticket
