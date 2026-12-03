from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("economy", "0264_parcel_wave1")]

    operations = [
        migrations.AddField(model_name="parcelcampaign", name="subject_b",
                            field=models.CharField(blank=True, default="", max_length=160)),
        migrations.AddField(model_name="parcelcampaign", name="variant_counts",
                            field=models.JSONField(blank=True, default=dict)),
    ]
