from django.contrib import admin

from apps.datasets.admin import ReadOnlyAdmin
from apps.validation.models import QualityReport, ValidationIssue


@admin.register(QualityReport)
class QualityReportAdmin(ReadOnlyAdmin):
    list_display = [
        "version",
        "input_records",
        "accepted_records",
        "rejected_records",
        "records_with_warnings",
    ]
    list_select_related = ["version__dataset"]


@admin.register(ValidationIssue)
class ValidationIssueAdmin(ReadOnlyAdmin):
    list_display = ["version", "rule", "category", "severity", "variable", "date_from", "date_to"]
    list_filter = ["category", "severity", "rule"]
    list_select_related = ["version__dataset"]
