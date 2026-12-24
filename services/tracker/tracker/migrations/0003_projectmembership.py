# Creates project memberships with one row per project, member and role.

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('tracker', '0002_task_due_date'),
    ]

    operations = [
        migrations.CreateModel(
            name='ProjectMembership',
            fields=[
                ('pk', models.CompositePrimaryKey('project_id', 'member_id', 'role', blank=True, editable=False, primary_key=True, serialize=False)),
                ('member_id', models.UUIDField()),
                ('role', models.CharField(choices=[('Mentor', 'Mentor'), ('Developer', 'Developer')], max_length=16)),
                ('active', models.BooleanField(default=True)),
                ('project', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='tracker.project')),
            ],
            options={
                'db_table': 'project_memberships',
                'constraints': [models.CheckConstraint(condition=models.Q(('role__in', ['Mentor', 'Developer'])), name='valid_project_membership_role')],
            },
        ),
    ]
