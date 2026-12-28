from django.db import models
from django.db.models import Q

from apps.datasets.models import DatasetVersion


class IngestionRun(models.Model):
    """The record of one ingestion attempt, kept whether or not it succeeded."""

    class Status(models.TextChoices):
        RUNNING = "running"
        SUCCEEDED = "succeeded", "Succeeded: new version stored"
        SKIPPED = "skipped", "Skipped: archive already ingested"
        FAILED = "failed"

    station_id = models.CharField(max_length=5)
    status = models.CharField(max_length=10, choices=Status, default=Status.RUNNING)
    source_url = models.URLField(max_length=500, blank=True)
    sha256 = models.CharField(max_length=64, blank=True)
    version = models.ForeignKey(
        DatasetVersion,
        on_delete=models.PROTECT,
        related_name="ingestion_runs",
        null=True,
        blank=True,
        help_text="The version created or, for a skipped run, the one that already existed",
    )
    observations_created = models.PositiveIntegerField(default=0)
    error = models.TextField(blank=True)
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-started_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(status__in=["running", "succeeded", "skipped", "failed"]),
                name="ingestion_status_known",
            ),
            models.CheckConstraint(
                condition=~Q(status__in=["succeeded", "skipped"]) | Q(version__isnull=False),
                name="ingestion_success_has_version",
            ),
        ]

    def __str__(self):
        return f"Run {self.pk} ({self.status})"
