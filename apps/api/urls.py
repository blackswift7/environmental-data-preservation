from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from rest_framework.routers import DefaultRouter

from apps.api import views

app_name = "api"

router = DefaultRouter()
router.register("datasets", views.DatasetViewSet, "dataset")
router.register("stations", views.StationViewSet, "station")
router.register("quality-reports", views.QualityReportViewSet, "quality-report")
router.register("packages", views.PackageViewSet, "package")

urlpatterns = [
    # Observations have no page of their own: a day is found with a date range.
    path(
        "observations/", views.ObservationViewSet.as_view({"get": "list"}), name="observation-list"
    ),
    path("schema/", SpectacularAPIView.as_view(), name="schema"),
    path("docs/", SpectacularSwaggerView.as_view(url_name="api:schema"), name="docs"),
    path("", include(router.urls)),
]
