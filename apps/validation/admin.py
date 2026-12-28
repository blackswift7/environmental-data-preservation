from django.contrib import admin

from apps.datasets.admin import ReadOnlyAdmin
from apps.validation.models import ValidationIssue


@admin.register(ValidationIssue)
class ValidationIssueAdmin(ReadOnlyAdmin):
    list_display = ["version", "rule", "severity", "variable", "date_from", "date_to"]
    list_filter = ["severity", "rule"]
    list_select_related = ["version__dataset"]
