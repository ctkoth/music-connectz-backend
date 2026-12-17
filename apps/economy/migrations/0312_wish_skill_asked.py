from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("economy", "0311_wish_skill"),
    ]

    operations = [
        migrations.AddField(model_name="wishitem", name="skill_asked", field=models.BooleanField(default=False)),
        migrations.AddField(model_name="wishitem", name="skill_auto", field=models.BooleanField(default=False)),
        migrations.AddField(model_name="lilithauto", name="skills_on", field=models.BooleanField(default=True)),
    ]
