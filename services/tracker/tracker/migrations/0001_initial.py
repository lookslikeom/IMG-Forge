# Creates the initial project and task tables and makes each task number unique within its project.

import django.db.models.deletion
import uuid
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
    ]

    operations = [
        migrations.CreateModel(
            name='Project',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('key', models.CharField(max_length=16, unique=True)),
                ('name', models.CharField(max_length=200)),
            ],
            options={
                'db_table': 'projects',
            },
        ),
        migrations.CreateModel(
            name='Task',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('number', models.PositiveIntegerField()),
                ('title', models.CharField(max_length=200)),
                ('state', models.CharField(choices=[('Backlog', 'Backlog'), ('Todo', 'Todo'), ('In Progress', 'In Progress'), ('In Review', 'In Review'), ('Blocked', 'Blocked'), ('Done', 'Done'), ('Cancelled', 'Cancelled')], default='Backlog', max_length=16)),
                ('priority', models.CharField(choices=[('Urgent', 'Urgent'), ('High', 'High'), ('Medium', 'Medium'), ('Low', 'Low')], default='Medium', max_length=8)),
                ('type', models.CharField(choices=[('Feature', 'Feature'), ('Bug', 'Bug'), ('Chore', 'Chore'), ('Docs', 'Docs')], max_length=8)),
                ('description_md', models.TextField(blank=True)),
                ('acceptance_criteria_md', models.TextField(blank=True)),
                ('version', models.PositiveIntegerField(default=1)),
                ('project', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='tracker.project')),
            ],
            options={
                'db_table': 'tasks',
                'constraints': [models.UniqueConstraint(fields=('project', 'number'), name='unique_project_task_number')],
            },
        ),
    ]
