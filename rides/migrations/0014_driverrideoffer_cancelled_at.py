from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("rides", "0013_driverrideoffer_booking_driverrideoffer_coordinates_and_more")]
    operations = [
        migrations.AddField("driverrideoffer", "cancelled_at", models.DateTimeField(blank=True, null=True)),
    ]
