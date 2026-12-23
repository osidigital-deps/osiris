# Generated manually for Boards Private/Public visibility + sharing (fork feature)
#
# Existing boards are backfilled to Private (is_public=False) per product decision:
# every board that already exists becomes visible only to its creator until they
# explicitly make it Public. New boards created after this migration default to
# Public (matching today's behavior), via the AlterField below.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("db", "0139_meeting_visibility"),
    ]

    operations = [
        migrations.AddField(
            model_name="board",
            name="is_public",
            field=models.BooleanField(db_index=True, default=False),
        ),
        migrations.AlterField(
            model_name="board",
            name="is_public",
            field=models.BooleanField(db_index=True, default=True),
        ),
        migrations.AddIndex(
            model_name="board",
            index=models.Index(
                fields=["workspace", "is_public", "-updated_at"],
                name="workspace_board_ws_vis",
            ),
        ),
    ]
