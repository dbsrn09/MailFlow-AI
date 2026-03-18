from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("mailflow", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="emailanalysis",
            name="status",
            field=models.CharField(choices=[("PENDING_REVIEW", "Pending review"), ("CONFIRMED", "Confirmed"), ("REJECTED", "Rejected")], default="PENDING_REVIEW", max_length=32),
        ),
        migrations.AddField(
            model_name="emailanalysis",
            name="validation_errors",
            field=models.JSONField(default=list),
        ),
        migrations.CreateModel(
            name="ApiQuota",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("plan", models.CharField(choices=[("FREE", "Free"), ("PRO", "Pro"), ("BUSINESS", "Business")], max_length=16, unique=True)),
                ("monthly_email_limit", models.IntegerField(default=50)),
                ("monthly_llm_token_limit", models.IntegerField(default=50000)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
        ),
        migrations.CreateModel(
            name="FinalStateSummary",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("user_key", models.CharField(max_length=128)),
                ("entity_type", models.CharField(max_length=64)),
                ("entity_key", models.CharField(max_length=128)),
                ("summary", models.JSONField(default=dict)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "unique_together": {("user_key", "entity_type", "entity_key")},
            },
        ),
        migrations.CreateModel(
            name="LLMCache",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("cache_key", models.CharField(max_length=128, unique=True)),
                ("result", models.JSONField(default=dict)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("expires_at", models.DateTimeField(blank=True, null=True)),
            ],
        ),
        migrations.CreateModel(
            name="Subscription",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("user_key", models.CharField(max_length=128, unique=True)),
                ("plan", models.CharField(choices=[("FREE", "Free"), ("PRO", "Pro"), ("BUSINESS", "Business")], default="FREE", max_length=16)),
                ("is_active", models.BooleanField(default=True)),
                ("current_period_start", models.DateTimeField(blank=True, null=True)),
                ("current_period_end", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
        ),
        migrations.CreateModel(
            name="UsageLog",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("user_key", models.CharField(max_length=128)),
                ("event_type", models.CharField(default="analysis", max_length=64)),
                ("model_tier", models.CharField(default="mini", max_length=32)),
                ("tokens_in", models.IntegerField(default=0)),
                ("tokens_out", models.IntegerField(default=0)),
                ("cost_usd_micros", models.BigIntegerField(default=0)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("message", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to="mailflow.emailmessage")),
            ],
        ),
        migrations.AddIndex(
            model_name="usagelog",
            index=models.Index(fields=["user_key", "created_at"], name="mailflow_usa_user_ke_f2f2a4_idx"),
        ),
        migrations.AddIndex(
            model_name="finalstatesummary",
            index=models.Index(fields=["user_key", "entity_type", "entity_key"], name="mailflow_fin_user_ke_1c06e9_idx"),
        ),
        migrations.AddIndex(
            model_name="llmcache",
            index=models.Index(fields=["expires_at"], name="mailflow_llm_expires_2b3b1d_idx"),
        ),
    ]

