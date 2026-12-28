from django.db import models
from django.db.models import Q

from apps.datasets.constraints import sha256_check


class Dataset(models.Model):
    """A dataset with a stable identity; its content lives in versions."""

    identifier = models.SlugField(max_length=100, unique=True)
    title = models.CharField(max_length=200)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["identifier"]

    def __str__(self):
        return self.identifier


class DatasetVersion(models.Model):
    """One exact source archive. Versions are added, never changed."""

    dataset = models.ForeignKey(Dataset, on_delete=models.PROTECT, related_name="versions")
    number = models.PositiveIntegerField()

    sha256 = models.CharField(max_length=64, help_text="Checksum of the source archive")
    file_name = models.CharField(max_length=255)
    file_size = models.PositiveBigIntegerField(help_text="Bytes")
    raw_path = models.CharField(max_length=255, help_text="Relative to DATA_DIR")
    source_url = models.URLField(max_length=500)
    source_last_modified = models.DateTimeField(null=True, blank=True)
    downloaded_at = models.DateTimeField()

    # Shows whether a new archive really contains new observations.
    observation_file_name = models.CharField(max_length=255)
    observation_file_sha256 = models.CharField(max_length=64)
    observation_count = models.PositiveIntegerField()

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["dataset", "-number"]
        constraints = [
            models.UniqueConstraint(fields=["dataset", "number"], name="unique_version_number"),
            models.UniqueConstraint(fields=["dataset", "sha256"], name="unique_version_checksum"),
            sha256_check("sha256", "version_sha256_valid"),
            sha256_check("observation_file_sha256", "version_observation_sha256_valid"),
            models.CheckConstraint(condition=Q(number__gt=0), name="version_number_positive"),
            models.CheckConstraint(condition=Q(file_size__gt=0), name="version_file_not_empty"),
            models.CheckConstraint(
                condition=Q(observation_count__gt=0), name="version_has_observations"
            ),
        ]

    def __str__(self):
        return f"{self.dataset} v{self.number}"


class DatasetMetadata(models.Model):
    """The description of one dataset version, written when the version is stored."""

    version = models.OneToOneField(
        DatasetVersion, on_delete=models.PROTECT, related_name="metadata"
    )
    jsonld = models.JSONField(help_text="schema.org description with provenance")
    data_dictionary = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["version"]
        verbose_name_plural = "dataset metadata"

    def __str__(self):
        return f"Metadata of {self.version}"
