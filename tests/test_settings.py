import pytest
from django.core.exceptions import ImproperlyConfigured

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
