from django.db import models
from django.db.models import F, Q

from apps.datasets.models import DatasetVersion


class ValidationIssue(models.Model):
    """One data quality finding in a dataset version.

    It points at the source data by date and line, not at a ClimateObservation: a rejected
    record or an absent day has no observation to point at.
    """

    class Severity(models.TextChoices):
        ERROR = "error"
        WARNING = "warning"
        INFO = "info"

    version = models.ForeignKey(
        DatasetVersion, on_delete=models.PROTECT, related_name="validation_issues"
    )
    rule = models.SlugField(max_length=50, db_index=False)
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
