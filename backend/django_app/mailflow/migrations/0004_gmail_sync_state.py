from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("mailflow", "0003_oauth_profile"),
    ]

    operations = [
        migrations.CreateModel(
            name="GmailSyncState",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("google_email", models.EmailField(max_length=254, unique=True)),
                ("last_history_id", models.BigIntegerField(default=0)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
        ),
    ]

