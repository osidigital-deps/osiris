from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("db", "0141_issue_review_date"),
    ]

    operations = [
        migrations.AddField(
            model_name="draftissue",
            name="review_date",
            field=models.DateField(blank=True, null=True),
        ),
    ]
