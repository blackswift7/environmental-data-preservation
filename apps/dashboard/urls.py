from django.urls import path

from apps.dashboard import views

app_name = "dashboard"

urlpatterns = [
    path("", views.overview, name="overview"),
    path("datasets/<slug:identifier>/", views.latest, name="latest"),
    path("datasets/<slug:identifier>/v<int:number>/", views.dataset, name="dataset"),
    path("datasets/<slug:identifier>/v<int:number>/explore/", views.explore, name="explore"),
    path("datasets/<slug:identifier>/v<int:number>/quality/", views.quality, name="quality"),
    path("datasets/<slug:identifier>/v<int:number>/packages/", views.packages, name="packages"),
    path(
        "datasets/<slug:identifier>/v<int:number>/packages/create/",
        views.package_create,
        name="package-create",
    ),
    path("datasets/<slug:identifier>/v<int:number>/files/<str:name>", views.file, name="file"),
    path("packages/<int:pk>/restore/", views.package_restore, name="package-restore"),
    path("recovery/", views.recovery, name="recovery"),
    path("recovery/<int:pk>/", views.recovery_run, name="recovery-run"),
]
