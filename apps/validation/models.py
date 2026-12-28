from django.db import models
from django.db.models import F, Q

from apps.datasets.models import DatasetVersion


class QualityReport(models.Model):
    """The quality report of one dataset version, written when the version is stored."""

    version = models.OneToOneField(
        DatasetVersion, on_delete=models.PROTECT, related_name="quality_report"
    )
    # Copies of the main numbers in data, for lists and filters.
    input_records = models.PositiveIntegerField()
    accepted_records = models.PositiveIntegerField()
    rejected_records = models.PositiveIntegerField()
    records_with_warnings = models.PositiveIntegerField()
    data = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(input_records=F("accepted_records") + F("rejected_records")),
                name="report_records_add_up",
            ),
        ]

    def __str__(self):
        return f"Quality report of {self.version}"


class ValidationIssue(models.Model):
    """One data quality finding in a dataset version.

    It points at the source data by date and line, not at a ClimateObservation: a rejected
    record or an absent day has no observation to point at.
    """

    class Category(models.TextChoices):
        MISSING = "missing", "Missing: the source has no value"
        INVALID = "invalid", "Invalid: the value or record cannot be right"
        UNUSUAL = "unusual", "Unusual: possible but rare"

    class Severity(models.TextChoices):
        ERROR = "error"
        WARNING = "warning"
        INFO = "info"

    version = models.ForeignKey(
        DatasetVersion, on_delete=models.PROTECT, related_name="validation_issues"
    )
    rule = models.SlugField(max_length=50, db_index=False)
    category = models.CharField(max_length=7, choices=Category)
    severity = models.CharField(max_length=7, choices=Severity)
    variable = models.CharField(max_length=30, blank=True, help_text="Field name, if one applies")
    # Consecutive days with the same problem are one issue.
    date_from = models.DateField(null=True, blank=True)
    date_to = models.DateField(null=True, blank=True)
    line = models.PositiveIntegerField(null=True, blank=True, help_text="Line in the source file")
    raw_value = models.TextField(blank=True)
    message = models.TextField()

    class Meta:
        ordering = ["version", "date_from", "id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(category__in=["missing", "invalid", "unusual"]),
                name="issue_category_known",
            ),
            models.CheckConstraint(
                condition=Q(severity__in=["error", "warning", "info"]), name="issue_severity_known"
            ),
            models.CheckConstraint(
                condition=Q(date_from__isnull=True, date_to__isnull=True)
                | Q(date_from__isnull=False, date_to__isnull=False, date_to__gte=F("date_from")),
                name="issue_period_valid",
            ),
        ]

    def __str__(self):
        return f"{self.rule}: {self.message}"
