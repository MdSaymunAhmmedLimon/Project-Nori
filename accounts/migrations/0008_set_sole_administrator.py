from django.db import migrations

from accounts.admin_setup_v1 import install_owner


def transition_existing_accounts(apps, schema_editor):
    user_model = apps.get_model("accounts", "User")
    database = schema_editor.connection.alias
    if user_model.objects.using(database).exists():
        install_owner(user_model, database)


class Migration(migrations.Migration):
    dependencies = [("accounts", "0007_profile_photo")]
    operations = [migrations.RunPython(transition_existing_accounts)]
