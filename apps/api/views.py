"""Read-only REST API."""

from django.conf import settings
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiResponse, extend_schema, extend_schema_view
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.viewsets import ReadOnlyModelViewSet

from apps.api import serializers
from apps.dashboard import signposting
from apps.datasets.models import Dataset, DatasetVersion
from apps.observations.models import ClimateObservation, WeatherStation
from apps.preservation.models import PreservationPackage
from apps.validation.models import QualityReport


class QueryMixin:
    """Check the query parameters of every request before using them."""

    query_class = serializers.NoQuery

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        query_class = self.query_class if self.action == "list" else serializers.NoQuery
        query = query_class(data=request.query_params)
        query.is_valid(raise_exception=True)
        self.query = query.validated_data


@extend_schema_view(
    list=extend_schema(summary="List datasets"),
    retrieve=extend_schema(summary="Show a dataset"),
)
class DatasetViewSet(QueryMixin, ReadOnlyModelViewSet):
    queryset = Dataset.objects.prefetch_related("versions__dataset")
    serializer_class = serializers.DatasetSerializer
    lookup_value_regex = "[0-9]{1,18}"

    @extend_schema(
        summary="Show the metadata of the latest version as JSON-LD",
        responses={200: OpenApiTypes.OBJECT, 404: OpenApiResponse(description="No version yet")},
    )
    @action(detail=True)
    def metadata(self, request, pk):
        version = self._versions().first()
        if version is None:
            raise NotFound("This dataset has no version.")
        return Response(version.metadata.jsonld)

    @extend_schema(
        summary="List the versions of a dataset",
        responses=serializers.VersionSerializer(many=True),
    )
    @action(detail=True)
    def versions(self, request, pk):
        page = self.paginate_queryset(self._versions())
        return self.get_paginated_response(serializers.VersionSerializer(page, many=True).data)

    def _versions(self):
        return self.get_object().versions.select_related("dataset", "metadata")


@extend_schema_view(
    list=extend_schema(summary="List weather stations"),
    retrieve=extend_schema(summary="Show a weather station"),
)
class StationViewSet(QueryMixin, ReadOnlyModelViewSet):
    queryset = WeatherStation.objects.prefetch_related("locations")
    serializer_class = serializers.StationSerializer
    lookup_field = "station_id"
    lookup_value_regex = "[0-9]{5}"


@extend_schema_view(
    list=extend_schema(
        summary="List daily observations",
        description="Give a station for its latest version, or the identifier of a version.",
        parameters=[serializers.ObservationQuery],
    )
)
class ObservationViewSet(QueryMixin, ReadOnlyModelViewSet):
    queryset = ClimateObservation.objects.none()  # for the API description
    serializer_class = serializers.ObservationSerializer
    query_class = serializers.ObservationQuery

    def get_queryset(self):
        if not hasattr(self, "query"):
            return self.queryset
        query = self.query
        if "version" in query:
            version = get_object_or_404(DatasetVersion, pk=query["version"])
        else:
            version = (
                DatasetVersion.objects.filter(
                    dataset__identifier=f"dwd-daily-kl-{query['station']}"
                )
                .order_by("-number")
                .first()
            )
            if version is None:
                raise NotFound("There is no data for this station.")
        found = ClimateObservation.objects.filter(version=version).select_related("station")
        if "station" in query:
            found = found.filter(station__station_id=query["station"])
        if "date_from" in query:
            found = found.filter(date__gte=query["date_from"])
        if "date_to" in query:
            found = found.filter(date__lte=query["date_to"])
        return found.order_by("version", "station", "date")


@extend_schema_view(
    list=extend_schema(summary="List data quality reports", parameters=[serializers.VersionQuery]),
    retrieve=extend_schema(summary="Show a data quality report"),
)
class QualityReportViewSet(QueryMixin, ReadOnlyModelViewSet):
    queryset = QualityReport.objects.select_related("version__dataset")
    serializer_class = serializers.QualityReportSerializer
    query_class = serializers.VersionQuery
    lookup_value_regex = "[0-9]{1,18}"

    def get_queryset(self):
        return filter_version(super().get_queryset(), getattr(self, "query", {}))


@extend_schema_view(
    list=extend_schema(summary="List preservation packages", parameters=[serializers.VersionQuery]),
    retrieve=extend_schema(summary="Show a preservation package"),
)
class PackageViewSet(QueryMixin, ReadOnlyModelViewSet):
    queryset = PreservationPackage.objects.select_related("version__dataset")
    serializer_class = serializers.PackageSerializer
    query_class = serializers.VersionQuery
    lookup_value_regex = "[0-9]{1,18}"

    def get_queryset(self):
        return filter_version(super().get_queryset(), getattr(self, "query", {}))

    @extend_schema(
        summary="Download a preservation package",
        responses={(200, "application/zip"): OpenApiTypes.BINARY},
    )
    @action(detail=True)
    def download(self, request, pk):
        package = self.get_object()
        try:
            file = (settings.DATA_DIR / package.path).open("rb")
        except FileNotFoundError as error:
            raise NotFound("The package file is not available.") from error
        version = package.version
        response = FileResponse(
            file,
            as_attachment=True,
            filename=f"{version.dataset.identifier}-v{version.number}.zip",
            content_type="application/zip",
        )
        response["Link"] = signposting.content_header(request, version)
        return response


def filter_version(queryset, query):
    return queryset.filter(version=query["version"]) if "version" in query else queryset
