# Generated manually for Whisper Flow Meetings Private/Public visibility (fork feature)

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("db", "0138_meetings"),
    ]

    operations = [
        migrations.AddField(
            model_name="meeting",
            name="is_public",
            field=models.BooleanField(db_index=True, default=False),
        ),
        migrations.AddIndex(
            model_name="meeting",
            index=models.Index(
                fields=["workspace", "is_public", "-created_at"],
                name="workspace_meeting_ws_vis",
            ),
        ),
    ]
