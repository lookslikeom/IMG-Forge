# Adds an optional member UUID to identify the person assigned to each task.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('tracker', '0003_projectmembership'),
    ]

    operations = [
        migrations.AddField(
            model_name='task',
            name='assignee_id',
            field=models.UUIDField(blank=True, null=True),
        ),
    ]
