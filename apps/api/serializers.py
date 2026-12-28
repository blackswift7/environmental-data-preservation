from django.urls import reverse
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.datasets.models import Dataset, DatasetVersion
from apps.observations.models import ClimateObservation, StationLocation, WeatherStation
from apps.observations.variables import VARIABLES
from apps.preservation.models import PreservationPackage
from apps.validation.models import QualityReport


class QuerySerializer(serializers.Serializer):
    """Check query parameters. An unknown name is an error, because it is usually a typo."""

    PAGINATION = {"page", "page_size", "format"}

    def validate(self, values):
        unknown = set(self.initial_data) - set(self.fields) - self.PAGINATION
        if unknown:
            raise serializers.ValidationError(
                dict.fromkeys(sorted(unknown), ["Unknown parameter."])
            )
        return values


class DateRangeQuery(QuerySerializer):
    date_from = serializers.DateField(required=False, help_text="First day, YYYY-MM-DD")
    date_to = serializers.DateField(required=False, help_text="Last day, YYYY-MM-DD")

    def validate(self, values):
        values = super().validate(values)
        if values.get("date_from") and values.get("date_to"):
            if values["date_from"] > values["date_to"]:
                raise serializers.ValidationError({"date_to": ["Must not be before date_from."]})
        return values


class StationField(serializers.RegexField):
    def __init__(self, **options):
        super().__init__(r"^[0-9]{5}$", help_text="Five digits, such as 01420", **options)


class ObservationQuery(DateRangeQuery):
    version = serializers.IntegerField(
        required=False, min_value=1, max_value=2**63 - 1, help_text="Identifier of a version"
    )
    station = StationField(required=False)

    def validate(self, values):
        values = super().validate(values)
        if "version" not in values and "station" not in values:
            raise serializers.ValidationError(
                {"station": ["Give a station (latest version) or a version."]}
            )
        return values


class VersionQuery(QuerySerializer):
    version = serializers.IntegerField(
        required=False, min_value=1, max_value=2**63 - 1, help_text="Identifier of a version"
    )


class NoQuery(QuerySerializer):
    pass


class VersionSerializer(serializers.ModelSerializer):
    dataset = serializers.SlugRelatedField(slug_field="identifier", read_only=True)

    class Meta:
        model = DatasetVersion
        fields = [
            "id",
            "dataset",
            "number",
            "sha256",
            "file_name",
            "file_size",
            "source_url",
            "source_last_modified",
            "downloaded_at",
            "observation_count",
            "created_at",
        ]


class DatasetSerializer(serializers.ModelSerializer):
    latest_version = serializers.SerializerMethodField()

    class Meta:
        model = Dataset
        fields = ["id", "identifier", "title", "created_at", "latest_version"]

    @extend_schema_field(VersionSerializer(allow_null=True))
    def get_latest_version(self, dataset):
        versions = dataset.versions.all()  # prefetched, the latest first
        return VersionSerializer(versions[0]).data if versions else None


class LocationSerializer(serializers.ModelSerializer):
    class Meta:
        model = StationLocation
        fields = ["name", "latitude", "longitude", "elevation", "valid_from", "valid_to"]


class StationSerializer(serializers.ModelSerializer):
    locations = serializers.SerializerMethodField(help_text="From the latest version")

    class Meta:
        model = WeatherStation
        fields = ["station_id", "locations"]

    @extend_schema_field(LocationSerializer(many=True))
    def get_locations(self, station):
        locations = list(station.locations.all())  # prefetched
        latest = max((item.version_id for item in locations), default=None)
        return LocationSerializer(
            [item for item in locations if item.version_id == latest], many=True
        ).data


class ObservationSerializer(serializers.ModelSerializer):
    station = serializers.SlugRelatedField(slug_field="station_id", read_only=True)

    class Meta:
        model = ClimateObservation
        fields = ["version", "station", "date", *(variable.field for variable in VARIABLES)]


class QualityReportSerializer(serializers.ModelSerializer):
    dataset = serializers.CharField(source="version.dataset.identifier")
    number = serializers.IntegerField(source="version.number")
    report = serializers.JSONField(source="data")

    class Meta:
        model = QualityReport
        fields = [
            "id",
            "dataset",
            "version",
            "number",
            "input_records",
            "accepted_records",
            "rejected_records",
            "records_with_warnings",
            "report",
        ]


class PackageSerializer(serializers.ModelSerializer):
    dataset = serializers.CharField(source="version.dataset.identifier")
    number = serializers.IntegerField(source="version.number")
    download = serializers.SerializerMethodField()

    class Meta:
        model = PreservationPackage
        fields = [
            "id",
            "dataset",
            "version",
            "number",
            "sha256",
            "file_size",
            "format_version",
            "created_at",
            "download",
        ]

    def get_download(self, package) -> str:
        path = reverse("api:package-download", args=[package.pk])
        return self.context["request"].build_absolute_uri(path)
