from unittest.mock import patch

import pytest
from django.db import OperationalError, connection


@pytest.mark.django_db
def test_health_reports_ok_with_a_real_database(client):
    assert connection.vendor == "postgresql"
    response = client.get("/health/")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}
    assert "no-store" in response["Cache-Control"]


def test_health_returns_503_without_leaking_details(client):
    error = OperationalError("connection to server at secret-host failed")
    with patch("config.health.connection.cursor", side_effect=error):
        response = client.get("/health/")
    assert response.status_code == 503
    assert response.json() == {"status": "error", "database": "unavailable"}
    assert "secret-host" not in response.content.decode()


def test_health_is_read_only(client):
    assert client.post("/health/").status_code == 405
