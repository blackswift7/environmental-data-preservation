import pytest


@pytest.fixture(autouse=True)
def isolated_environment(settings, tmp_path, monkeypatch):
    """Tests write to a temporary directory and never wait between retries."""
    settings.DATA_DIR = tmp_path / "data"
    monkeypatch.setattr("apps.ingestion.download.time.sleep", lambda seconds: None)
