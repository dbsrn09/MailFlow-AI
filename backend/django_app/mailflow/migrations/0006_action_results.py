from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("mailflow", "0005_smart_filter_profile"),
    ]

    operations = [
        migrations.AddField(
            model_name="emailanalysis",
            name="action_results",
            field=models.JSONField(default=list),
        ),
    ]

