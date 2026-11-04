"""Read-only preflight for the constraints introduced in migration 0010.

Keep this compatible with historical models: migrations call it through Apps.
Diagnostics deliberately contain record IDs rather than names or addresses.
"""
from django.db.models import Count, Q
from django.db.models.functions import Lower, Trim


def inspect_integrity(apps, database="default"):
    issues = []

    def duplicates(model, fields, *, normalized=None, condition=None):
        rows = apps.get_model("rides", model).objects.using(database).all()
        if condition is not None:
            rows = rows.filter(condition)
        if normalized:
            rows = rows.annotate(normalized_key=Lower(Trim(normalized)))
            fields = [*fields, "normalized_key"]
        groups = rows.order_by().values(*fields).annotate(total=Count("pk")).filter(total__gt=1)
        count = groups.count()
        if count:
            samples = []
            for group in groups[:5]:
                key = {field: group[field] for field in fields}
                samples.append(", ".join(str(pk) for pk in rows.filter(**key).order_by("pk").values_list("pk", flat=True)[:5]))
            issues.append(f"{model}: {count} duplicate group(s); record IDs: {'; '.join(samples)}")

    duplicates("SavedPlace", ["user_id"], normalized="label")
    duplicates("PromoCode", [], normalized="code")
    duplicates("ScheduledRide", ["quote_id"], condition=Q(cancelled_at__isnull=True))
    duplicates("RideStop", ["quote_id", "stop_order"])
    for model, condition in (
        ("SavedPlace", Q(latitude__lt=-90) | Q(latitude__gt=90) | Q(longitude__lt=-180) | Q(longitude__gt=180)),
        ("RideStop", Q(stop_order__lt=1)),
    ):
        rows = apps.get_model("rides", model).objects.using(database).filter(condition)
        count = rows.count()
        if count:
            ids = ", ".join(str(pk) for pk in rows.order_by("pk").values_list("pk", flat=True)[:5])
            issues.append(f"{model}: {count} invalid record(s); record IDs: {ids}")
    return issues
