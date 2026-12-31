from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("db", "0140_board_visibility"),
    ]

    operations = [
        migrations.AddField(
            model_name="issue",
            name="review_date",
            field=models.DateField(blank=True, null=True),
        ),
    ]
