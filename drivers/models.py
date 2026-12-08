from decimal import Decimal
from pathlib import PurePosixPath

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models.functions import Lower

from .validators import validate_license_expiry, validate_vehicle_year


class DriverProfileQuerySet(models.QuerySet):
    def blocked_from_rides(self):
        from django.utils import timezone
        from payments.models import Payment

        now = timezone.now()
        overdue = Payment.objects.filter(commission_due_at__lte=now, commission_paid_at__isnull=True)
        return self.filter(models.Q(restricted_until__gt=now) | models.Q(user_id__in=overdue.values("ride__driver_id")))


class DriverProfile(models.Model):
    objects = DriverProfileQuerySet.as_manager()

    class Verification(models.TextChoices):
        PENDING = "PENDING", "Awaiting review"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Needs changes"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="driver_profile",
        limit_choices_to={"role": "DRIVER"},
    )
    license_number = models.CharField(max_length=64, unique=True)
    license_expiry_date = models.DateField(validators=[validate_license_expiry])
    verification_status = models.CharField(max_length=8, choices=Verification.choices, default=Verification.PENDING)
    restricted_until = models.DateTimeField(null=True, blank=True)
    review_note = models.CharField(max_length=300, blank=True)
    is_online = models.BooleanField(default=False, db_index=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    location_updated_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(Lower("license_number"), name="drivers_license_ci_unique"),
        ]

    def clean(self):
        super().clean()
        if self.user_id and self.user.role != "DRIVER":
            raise ValidationError({"user": "Only riders can have a rider profile."})

    def save(self, *args, **kwargs):
        self.license_number = self.license_number.strip().upper()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Rider: {self.user.username}"


class Vehicle(models.Model):
    class VehicleClass(models.TextChoices):
        STANDARD = "STANDARD", "Standard"
        COMFORT = "COMFORT", "Premium car"
        XL = "XL", "XL (6-Seater)"
        MOTO = "MOTO", "Motorbike"

    driver = models.OneToOneField(
        DriverProfile, on_delete=models.CASCADE, related_name="vehicle"
    )
    license_plate = models.CharField(max_length=32, unique=True)
    vehicle_class = models.CharField(
        max_length=10, choices=VehicleClass.choices, default=VehicleClass.STANDARD
    )
    make = models.CharField(max_length=50)

    model = models.CharField(max_length=50)
    color = models.CharField(max_length=30)
    year = models.PositiveSmallIntegerField(validators=[validate_vehicle_year])
    seats = models.PositiveSmallIntegerField(
        default=4, validators=[MinValueValidator(1), MaxValueValidator(8)]
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(Lower("license_plate"), name="drivers_plate_ci_unique"),
            models.CheckConstraint(
                condition=models.Q(seats__gte=1, seats__lte=8),
                name="drivers_vehicle_valid_seats",
            ),
        ]

    def save(self, *args, **kwargs):
        self.license_plate = self.license_plate.strip().upper()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.license_plate} ({self.make} {self.model})"


def driver_document_upload_path(instance, filename):
    """Store driver documents under driver_docs/<driver_pk>/<filename>."""
    return f"driver_docs/{instance.driver.pk}/{filename}"


class DriverDocumentManager(models.Manager):
    def get_queryset(self):
        # Lists, approval checks, and dashboards never need the document bytes.
        return super().get_queryset().defer("content")


class DriverDocument(models.Model):
    class DocType(models.TextChoices):
        LICENSE_FRONT = "LICENSE_FRONT", "Driving licence (front)"
        LICENSE_BACK = "LICENSE_BACK", "Driving licence (back)"
        VEHICLE_FRONT = "VEHICLE_FRONT", "Vehicle photo (front)"
        VEHICLE_BACK = "VEHICLE_BACK", "Vehicle photo (back)"
        VEHICLE_SIDE = "VEHICLE_SIDE", "Vehicle photo (side)"
        INSURANCE = "INSURANCE", "Insurance certificate"
        OTHER = "OTHER", "Other document"

    class ReviewStatus(models.TextChoices):
        PENDING = "PENDING", "Awaiting review"
        ACCEPTED = "ACCEPTED", "Accepted"
        REJECTED = "REJECTED", "Rejected"

    driver = models.ForeignKey(
        DriverProfile, on_delete=models.CASCADE, related_name="documents"
    )
    doc_type = models.CharField(max_length=20, choices=DocType.choices)
    file = models.FileField(upload_to=driver_document_upload_path)
    # Keep the existing filename column for upgrades and legacy disk downloads.
    # Bounded uploads belong to the document row, so replacement/deletion is atomic.
    content = models.BinaryField(null=True, editable=False)
    objects = DriverDocumentManager()
    review_status = models.CharField(
        max_length=8, choices=ReviewStatus.choices, default=ReviewStatus.PENDING
    )
    review_note = models.CharField(max_length=300, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-uploaded_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["driver", "doc_type"],
                name="driver_doc_type_unique",
            )
        ]

    def __str__(self):
        return f"{self.driver} — {self.get_doc_type_display()}"

    def save(self, *args, **kwargs):
        if self.file and not self.file._committed:
            from .documents import MAX_DOCUMENT_BYTES, validate_document

            upload = self.file.file
            validate_document(upload)
            upload.seek(0)
            content = upload.read(MAX_DOCUMENT_BYTES + 1)
            if not content or len(content) > MAX_DOCUMENT_BYTES:
                raise ValidationError("Choose a document up to 3 MB.")
            self.content = content
            # Assign a committed filename: FileField must not write to local disk.
            filename = self.file.field.generate_filename(self, upload.name)
            path = PurePosixPath(filename)
            available = self.file.field.max_length - len(str(path.parent)) - 1
            filename = str(path.parent / (path.stem[:available - len(path.suffix)] + path.suffix))
            self.file = filename
            if kwargs.get("update_fields") is not None:
                kwargs["update_fields"] = set(kwargs["update_fields"]) | {"file", "content"}
        super().save(*args, **kwargs)

    def open_file(self):
        content = self.content
        if content is not None:
            return ContentFile(bytes(content), name=self.file.name)
        return self.file.open("rb")


class PayoutRequest(models.Model):
    class Method(models.TextChoices):
        BANK = "BANK", "Bank Transfer"
        BKASH = "BKASH", "bKash"
        NAGAD = "NAGAD", "Nagad"

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"
        PAID = "PAID", "Paid"

    driver = models.ForeignKey(
        DriverProfile, on_delete=models.CASCADE, related_name="payout_requests"
    )
    amount = models.DecimalField(
        max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("10.00"))]
    )
    payout_method = models.CharField(max_length=10, choices=Method.choices)
    account_details = models.CharField(max_length=200)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    admin_note = models.CharField(max_length=300, blank=True)
    requested_at = models.DateTimeField(auto_now_add=True)
    processed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-requested_at"]

    def __str__(self):
        return f"{self.driver} - {self.amount} ({self.get_status_display()})"

