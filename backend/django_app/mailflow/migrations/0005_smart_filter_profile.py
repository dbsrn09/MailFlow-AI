from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("mailflow", "0004_gmail_sync_state"),
    ]

    operations = [
        migrations.AddField(
            model_name="userprofile",
            name="gmail_fullsync_query",
            field=models.TextField(blank=True, default=""),
        ),
        migrations.AddField(
            model_name="userprofile",
            name="gmail_fullsync_label_ids",
            field=models.JSONField(default=list),
        ),
        migrations.AddField(
            model_name="userprofile",
            name="whitelist_sender_domains",
            field=models.JSONField(default=list),
        ),
        migrations.AddField(
            model_name="userprofile",
            name="blacklist_keywords",
            field=models.JSONField(default=list),
        ),
    ]

