from django.db import models


def sha256_check(field, name):
    """A database rule that a text field holds a SHA-256 checksum in lowercase hexadecimal."""
    return models.CheckConstraint(
        condition=models.Q(**{f"{field}__regex": r"^[0-9a-f]{64}$"}), name=name
    )
