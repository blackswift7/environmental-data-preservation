import pytest
from django.core.exceptions import ImproperlyConfigured

from apps.validation.config import load_rules
from config.env import env_bool, env_int, env_list, env_str


@pytest.mark.parametrize("value", [None, "", "  "])
def test_required_variable_must_have_a_value(monkeypatch, value):
    monkeypatch.delenv("EXAMPLE", raising=False)
    if value is not None:
        monkeypatch.setenv("EXAMPLE", value)
    with pytest.raises(ImproperlyConfigured, match="EXAMPLE"):
        env_str("EXAMPLE")
    assert env_str("EXAMPLE", default="fallback") == "fallback"


@pytest.mark.parametrize(
    ("value", "expected"), [("true", True), ("1", True), ("False", False), ("0", False)]
)
def test_boolean_values(monkeypatch, value, expected):
    monkeypatch.setenv("EXAMPLE", value)
    assert env_bool("EXAMPLE") is expected


def test_misspelled_boolean_is_an_error(monkeypatch):
    monkeypatch.setenv("EXAMPLE", "ture")
    with pytest.raises(ImproperlyConfigured):
        env_bool("EXAMPLE")


def test_list_values(monkeypatch):
    monkeypatch.setenv("EXAMPLE", "a.example, b.example,")
    assert env_list("EXAMPLE") == ["a.example", "b.example"]
    monkeypatch.delenv("EXAMPLE")
    assert env_list("EXAMPLE", default=["localhost"]) == ["localhost"]


def test_positive_integer_values(monkeypatch):
    monkeypatch.delenv("EXAMPLE", raising=False)
    assert env_int("EXAMPLE", default=5) == 5
    monkeypatch.setenv("EXAMPLE", "30")
    assert env_int("EXAMPLE", default=5) == 30
    for value in ("0", "-1", "ten", "1.5"):
        monkeypatch.setenv("EXAMPLE", value)
        with pytest.raises(ImproperlyConfigured):
            env_int("EXAMPLE", default=5)


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("humidity = {", "humidty = {", "humidty"),
        ("max_rejected_percent = 1.0", "max_rejected_percent = 101", "between 0 and 100"),
        ('severity = "error"', 'severity = "fatal"', "fatal"),
        ("[unusual]", "[rare]", "sections"),
        ("[ranges]", "[ranges", "TOMLDecodeError"),
        ("iqr_factor = 3", "", "iqr_factor"),
    ],
)
def test_mistakes_in_the_quality_rules_are_reported(settings, tmp_path, old, new, message):
    text = settings.QUALITY_RULES_FILE.read_text(encoding="utf-8")
    assert old in text
    settings.QUALITY_RULES_FILE = tmp_path / "rules.toml"
    settings.QUALITY_RULES_FILE.write_text(text.replace(old, new, 1), encoding="utf-8")
    with pytest.raises(ImproperlyConfigured, match=message):
        load_rules()
