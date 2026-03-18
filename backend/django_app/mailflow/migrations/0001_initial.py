from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="EmailMessage",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("provider", models.CharField(default="gmail", max_length=64)),
                ("provider_message_id", models.CharField(max_length=255, unique=True)),
                ("thread_id", models.CharField(blank=True, default="", max_length=255)),
                ("from_email", models.EmailField(blank=True, default="", max_length=254)),
                ("to_emails", models.JSONField(default=list)),
                ("cc_emails", models.JSONField(default=list)),
                ("subject", models.TextField(blank=True, default="")),
                ("sent_at", models.DateTimeField(blank=True, null=True)),
                ("raw_headers", models.JSONField(default=dict)),
                ("raw_body", models.TextField(blank=True, default="")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
        ),
        migrations.CreateModel(
            name="EmailAnalysis",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("industry", models.CharField(blank=True, default="", max_length=128)),
                ("intent", models.CharField(blank=True, default="", max_length=128)),
                ("confidence", models.FloatField(default=0.0)),
                ("extracted_data", models.JSONField(default=dict)),
                ("model_name", models.CharField(blank=True, default="", max_length=128)),
                ("prompt_version", models.CharField(blank=True, default="", max_length=64)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "message",
                    models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="analyses", to="mailflow.emailmessage"),
                ),
            ],
        ),
    ]

