# Creates the local profile cache and the record of event IDs Tracker has already processed.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('tracker', '0004_task_assignee'),
    ]

    operations = [
        migrations.CreateModel(
            name='MemberCache',
            fields=[
                ('member_id', models.UUIDField(primary_key=True, serialize=False)),
                ('handle', models.CharField(max_length=100)),
                ('display_name', models.CharField(max_length=200)),
                ('avatar_url', models.TextField(blank=True)),
                ('kind', models.CharField(max_length=16)),
                ('status', models.CharField(max_length=16)),
                ('version', models.PositiveBigIntegerField()),
            ],
            options={
                'db_table': 'member_cache',
            },
        ),
        migrations.CreateModel(
            name='ProcessedEvent',
            fields=[
                ('event_id', models.UUIDField(primary_key=True, serialize=False)),
                ('processed_at', models.DateTimeField(auto_now_add=True)),
            ],
            options={
                'db_table': 'processed_event',
            },
        ),
    ]
