# Add task authors, labels, comments, handoffs, inbox notices, timeline, PR links and the outbox.

import django.db.models.deletion
import uuid
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('tracker', '0005_member_cache'),
    ]

    operations = [
        migrations.AddField(
            model_name='task',
            name='creator_id',
            field=models.UUIDField(blank=True, null=True),
        ),
        migrations.CreateModel(
            name='Comment',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('author_id', models.UUIDField()),
                ('body_md', models.TextField()),
                ('visibility', models.CharField(choices=[('public', 'Public'), ('internal', 'Internal')], max_length=8)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('task', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='comments', to='tracker.task')),
            ],
            options={
                'db_table': 'comments',
                'ordering': ['created_at', 'id'],
            },
        ),
        migrations.CreateModel(
            name='Handoff',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('by_member_id', models.UUIDField()),
                ('from_member_id', models.UUIDField(null=True)),
                ('to_member_id', models.UUIDField()),
                ('note', models.TextField()),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('task', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='tracker.task')),
            ],
            options={
                'db_table': 'handoffs',
            },
        ),
        migrations.CreateModel(
            name='InboxNotice',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('member_id', models.UUIDField()),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('read_at', models.DateTimeField(null=True)),
                ('handoff', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, to='tracker.handoff')),
            ],
            options={
                'db_table': 'inbox_notices',
            },
        ),
        migrations.CreateModel(
            name='Label',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('name', models.CharField(max_length=80)),
                ('project', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='tracker.project')),
            ],
            options={
                'db_table': 'labels',
            },
        ),
        migrations.AddField(
            model_name='task',
            name='labels',
            field=models.ManyToManyField(blank=True, db_table='task_labels', related_name='tasks', to='tracker.label'),
        ),
        migrations.CreateModel(
            name='OutboxEvent',
            fields=[
                ('event_id', models.UUIDField(primary_key=True, serialize=False)),
                ('event_type', models.CharField(max_length=64)),
                ('envelope', models.BinaryField()),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('published_at', models.DateTimeField(null=True)),
            ],
            options={
                'db_table': 'outbox',
                'indexes': [models.Index(condition=models.Q(('published_at', None)), fields=['created_at', 'event_id'], name='tracker_pending_events')],
            },
        ),
        migrations.CreateModel(
            name='PullRequestLink',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('repo', models.CharField(max_length=255)),
                ('number', models.PositiveIntegerField()),
                ('url', models.URLField()),
                ('head_sha', models.CharField(max_length=64)),
                ('state', models.CharField(max_length=32)),
                ('task', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='pull_request', to='tracker.task')),
            ],
            options={
                'db_table': 'pull_request_links',
            },
        ),
        migrations.CreateModel(
            name='TimelineEntry',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('actor_id', models.UUIDField()),
                ('kind', models.CharField(max_length=40)),
                ('details', models.JSONField()),
                ('source_url', models.TextField()),
                ('correlation_id', models.CharField(max_length=128)),
                ('occurred_at', models.DateTimeField(auto_now_add=True)),
                ('task', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='timeline', to='tracker.task')),
            ],
            options={
                'db_table': 'timeline_entries',
                'ordering': ['occurred_at', 'id'],
            },
        ),
        migrations.AddConstraint(
            model_name='label',
            constraint=models.UniqueConstraint(fields=('project', 'name'), name='unique_project_label'),
        ),
        migrations.AddConstraint(
            model_name='pullrequestlink',
            constraint=models.UniqueConstraint(fields=('repo', 'number'), name='unique_repo_pr'),
        ),
    ]
