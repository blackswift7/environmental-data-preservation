from django.db import models
from django.db.models import F, Q

from apps.datasets.constraints import sha256_check
from apps.datasets.models import DatasetVersion


class PreservationPackage(models.Model):
    """An exported archive of one dataset version. The file is never changed after export."""

    version = models.ForeignKey(DatasetVersion, on_delete=models.PROTECT, related_name="packages")
    sha256 = models.CharField(max_length=64, unique=True)
    file_size = models.PositiveBigIntegerField(help_text="Bytes")
    path = models.CharField(max_length=255, unique=True, help_text="Relative to DATA_DIR")
    format_version = models.CharField(max_length=20, help_text="Package layout of this software")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            sha256_check("sha256", "package_sha256_valid"),
            models.CheckConstraint(condition=Q(file_size__gt=0), name="package_not_empty"),
        ]

    def __str__(self):
        return f"{self.version} package {self.sha256[:12]}"


class RestoreRun(models.Model):
    """One attempt to restore a package into a separate database.

    The history is kept in the main database, so it also covers attempts that failed.
    """

    class Status(models.TextChoices):
        RUNNING = "running"
        SUCCEEDED = "succeeded"
        FAILED = "failed"

    status = models.CharField(max_length=10, choices=Status, default=Status.RUNNING)
    file_name = models.CharField(max_length=255)
    # Empty if the file could not be read at all.
    package_sha256 = models.CharField(max_length=64, blank=True)
    # A package from another installation has no entry here.
    package = models.ForeignKey(
        PreservationPackage,
        on_delete=models.PROTECT,
        related_name="restore_runs",
        null=True,
        blank=True,
    )
    target_database = models.CharField(max_length=63)
    original_count = models.PositiveIntegerField(null=True, blank=True)
    restored_count = models.PositiveIntegerField(null=True, blank=True)
    report = models.JSONField(default=dict, blank=True)
    error = models.TextField(blank=True)
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-started_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(package_sha256="") | Q(package_sha256__regex=r"^[0-9a-f]{64}$"),
                name="restore_sha256_valid",
            ),
            models.CheckConstraint(
                condition=Q(status__in=["running", "succeeded", "failed"]),
                name="restore_status_known",
            ),
            models.CheckConstraint(
                condition=~Q(status="succeeded")
                | Q(original_count__isnull=False, restored_count=F("original_count")),
                name="restore_success_is_complete",
            ),
        ]

    def __str__(self):
        return f"Restore {self.pk} ({self.status})"
