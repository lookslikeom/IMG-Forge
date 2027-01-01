# Defines the Tracker tables for projects, roles, tasks, cached profiles and processed events.

import uuid

from django.db import models
from django.db.models.functions import Lower


class Project(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "Active"
        ARCHIVED = "Archived"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    key = models.CharField(max_length=16, unique=True)
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    # Identity owns the project lead. Tracker stores only the member UUID.
    lead_member_id = models.UUIDField(null=True, blank=True)
    github_repo = models.CharField(max_length=255, null=True, blank=True)
    status = models.CharField(max_length=16, choices=Status, default=Status.ACTIVE)

    class Meta:
        db_table = "projects"
        constraints = [
            models.UniqueConstraint(Lower("github_repo"), name="unique_project_github_repo"),
            models.CheckConstraint(condition=models.Q(status__in=["Active", "Archived"]),
                                   name="valid_project_status"),
        ]


class ProjectMembership(models.Model):
    class Role(models.TextChoices):
        MENTOR = "Mentor"
        DEVELOPER = "Developer"

    # A member can hold both roles in one project, with one row per role.
    pk = models.CompositePrimaryKey("project_id", "member_id", "role")
    project = models.ForeignKey(Project, on_delete=models.PROTECT)
    member_id = models.UUIDField()
    role = models.CharField(max_length=16, choices=Role)
    active = models.BooleanField(default=True)

    class Meta:
        db_table = "project_memberships"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(role__in=["Mentor", "Developer"]),
                name="valid_project_membership_role",
            ),
        ]


class Task(models.Model):
    class State(models.TextChoices):
        BACKLOG = "Backlog"
        TODO = "Todo"
        IN_PROGRESS = "In Progress"
        IN_REVIEW = "In Review"
        BLOCKED = "Blocked"
        DONE = "Done"
        CANCELLED = "Cancelled"

    class Priority(models.TextChoices):
        URGENT = "Urgent"
        HIGH = "High"
        MEDIUM = "Medium"
        LOW = "Low"

    class Type(models.TextChoices):
        FEATURE = "Feature"
        BUG = "Bug"
        CHORE = "Chore"
        DOCS = "Docs"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(Project, on_delete=models.PROTECT)
    number = models.PositiveIntegerField()
    title = models.CharField(max_length=200)
    due_date = models.DateField(null=True, blank=True)
    # Identity owns this UUID. Tracker checks the account through gRPC when assigning work.
    assignee_id = models.UUIDField(null=True, blank=True)
    creator_id = models.UUIDField(null=True, blank=True)
    labels = models.ManyToManyField("Label", related_name="tasks", blank=True, db_table="task_labels")
    state = models.CharField(max_length=16, choices=State, default=State.BACKLOG)
    priority = models.CharField(max_length=8, choices=Priority, default=Priority.MEDIUM)
    type = models.CharField(max_length=8, choices=Type)
    description_md = models.TextField(blank=True)
    acceptance_criteria_md = models.TextField(blank=True)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        db_table = "tasks"
        constraints = [
            models.UniqueConstraint(fields=["project", "number"], name="unique_project_task_number"),
        ]


class Label(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(Project, on_delete=models.PROTECT)
    name = models.CharField(max_length=80)

    class Meta:
        db_table = "labels"
        constraints = [
            models.UniqueConstraint(fields=["project", "name"], name="unique_project_label"),
        ]


class Comment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="comments")
    author_id = models.UUIDField()
    body_md = models.TextField()
    visibility = models.CharField(max_length=8, choices=[("public", "Public"), ("internal", "Internal")])
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "comments"
        ordering = ["created_at", "id"]


class Handoff(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    task = models.ForeignKey(Task, on_delete=models.CASCADE)
    by_member_id = models.UUIDField()
    from_member_id = models.UUIDField(null=True)
    to_member_id = models.UUIDField()
    note = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "handoffs"


class InboxNotice(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    member_id = models.UUIDField()
    handoff = models.OneToOneField(Handoff, on_delete=models.CASCADE)
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True)

    class Meta:
        db_table = "inbox_notices"


class TimelineEntry(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="timeline")
    # GitHub system evidence has no human actor; normal task actions retain their member UUID.
    actor_id = models.UUIDField(null=True, blank=True)
    kind = models.CharField(max_length=40)
    details = models.JSONField()
    source_url = models.TextField()
    correlation_id = models.CharField(max_length=128)
    occurred_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "timeline_entries"
        constraints = [models.UniqueConstraint(
            fields=["task", "kind", "correlation_id"],
            condition=models.Q(kind__in=["github.ci_completed", "github.ai_review"]),
            name="unique_github_timeline_result",
        )]
        ordering = ["occurred_at", "id"]


class PullRequestLink(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    task = models.OneToOneField(Task, on_delete=models.CASCADE, related_name="pull_request")
    repo = models.CharField(max_length=255)
    number = models.PositiveIntegerField()
    url = models.URLField()
    head_sha = models.CharField(max_length=64)
    state = models.CharField(max_length=32)
    github_updated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "pull_request_links"
        constraints = [models.UniqueConstraint(fields=["repo", "number"], name="unique_repo_pr")]


class OutboxEvent(models.Model):
    event_id = models.UUIDField(primary_key=True)
    event_type = models.CharField(max_length=64)
    envelope = models.BinaryField()
    created_at = models.DateTimeField(auto_now_add=True)
    published_at = models.DateTimeField(null=True)

    class Meta:
        db_table = "outbox"
        indexes = [models.Index(fields=["created_at", "event_id"], condition=models.Q(published_at=None),
                                name="tracker_pending_events")]


# One local profile per member lets several tasks refer to the same display information.
class MemberCache(models.Model):
    member_id = models.UUIDField(primary_key=True)
    handle = models.CharField(max_length=100)
    display_name = models.CharField(max_length=200)
    avatar_url = models.TextField(blank=True)
    kind = models.CharField(max_length=16)
    status = models.CharField(max_length=16)
    version = models.PositiveBigIntegerField()

    class Meta:
        db_table = "member_cache"


class ProcessedEvent(models.Model):
    event_id = models.UUIDField(primary_key=True)
    processed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "processed_event"


class PendingGithubResult(models.Model):
    """Evidence received before its PR link; resolve when the link arrives."""

    delivery_id = models.UUIDField(primary_key=True)
    repo = models.CharField(max_length=255)
    pr_number = models.PositiveIntegerField()
    head_sha = models.CharField(max_length=64)
    payload = models.BinaryField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "pending_github_results"
        indexes = [models.Index(fields=["repo", "pr_number", "head_sha"], name="pending_github_reference")]
